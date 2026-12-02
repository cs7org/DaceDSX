/*
MIT License

Copyright 2021 Moritz Gütlein

This code was originally published under the Apache 2.0 License (http://www.apache.org/licenses/LICENSE-2.0) in 2021.
In 2025, it has been relicensed under the MIT License (https://choosealicense.com/licenses/mit/) with the explicit permission of all copyright holders.
*/
package eu.fau.cs7.daceDS.SimService;

import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Objects;
import java.util.UUID;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;

import org.apache.log4j.Logger;

import eu.fau.cs7.daceDS.Component.Config;
import eu.fau.cs7.daceDS.datamodel.Scenario;
import io.fabric8.kubernetes.api.model.DeletionPropagation;
import io.fabric8.kubernetes.api.model.EnvVar;
import io.fabric8.kubernetes.api.model.PodSpecBuilder;
import io.fabric8.kubernetes.api.model.batch.v1.Job;
import io.fabric8.kubernetes.api.model.batch.v1.JobBuilder;
import io.fabric8.kubernetes.api.model.batch.v1.JobCondition;
import io.fabric8.kubernetes.client.ConfigBuilder;
import io.fabric8.kubernetes.client.KubernetesClient;
import io.fabric8.kubernetes.client.KubernetesClientBuilder;

/** Runs a single wrapper as a Kubernetes Job. */
final class KubernetesJobExecutor extends Thread implements WrapperExecution {
    private static final Logger logger = Logger.getLogger(KubernetesJobExecutor.class);
    private static final int REQUEST_TIMEOUT_MS = 5_000;
    private static final int POLL_MS = 500;
    private static final int STOP_TIMEOUT_MS = 10_000;
    private static final String DATA_VOLUME = "simservice-data";
    private static final String CONFIG_VOLUME = "wrapper-config";
    private static final String ATTEMPT_LABEL = "simservice-attempt";

    private final String scenarioId;
    private final String instanceId;
    private final String type;
    private final String namespace;
    private final String claim;
    private final String image;
    private final List<String> command;
    private final String jobName;
    private final String attemptId = UUID.randomUUID().toString();
    private final CountDownLatch startup = new CountDownLatch(1);
    private volatile boolean cancelled;
    private volatile boolean started;
    private volatile boolean running;
    private volatile int exitCode = -1;

    static WrapperLauncher launcher() {
        String namespace = requiredConfig("kubernetesNamespace");
        String claim = requiredConfig("kubernetesVolumeClaim");
        return (scenario, type, id) -> new KubernetesJobExecutor(scenario, type, id, namespace, claim);
    }

    KubernetesJobExecutor(Scenario scenario, String type, String instanceId, String namespace, String claim) {
        this.scenarioId = scenario.getScenarioID().toString();
        if (!scenarioId.matches("[A-Za-z0-9._-]+") || scenarioId.equals(".") || scenarioId.equals("..")) {
            throw new IllegalArgumentException("Invalid Kubernetes scenario directory: " + scenarioId);
        }
        this.instanceId = instanceId;
        this.type = type;
        this.namespace = namespace;
        this.claim = claim;
        String wrapper = "kubernetesWrapper." + type.toLowerCase(Locale.ROOT);
        this.image = requiredConfig(wrapper + ".image");
        String entrypoint = Config.get(wrapper + ".command", "").trim();
        this.command = entrypoint.isEmpty() ? List.of() : Arrays.asList(entrypoint.split("\\s*,\\s*"));
        this.jobName = jobName(scenarioId, instanceId);
    }

    private static String requiredConfig(String key) {
        String value = Config.get(key, "").trim();
        if (value.isEmpty()) throw new IllegalArgumentException("Missing SimService setting: " + key);
        return value;
    }

    private static String jobName(String scenarioId, String instanceId) {
        String key = scenarioId + "/" + instanceId;
        String prefix = key.toLowerCase(Locale.ROOT).replaceAll("[^a-z0-9]+", "-")
            .replaceAll("^-|-$", "");
        prefix = prefix.substring(0, Math.min(42, prefix.length()));
        String hash = UUID.nameUUIDFromBytes(key.getBytes(StandardCharsets.UTF_8)).toString().substring(0, 12);
        return "sim-" + prefix + "-" + hash;
    }

    Job createJobSpec() {
        // The standalone scenario ID scopes the PVC paths and wrapper run environment.
        String taskDir = "/data/resources/" + scenarioId;
        String resultsDir = "/data/results/" + scenarioId;
        String workingResources = "/work/resources";
        String configMap = Config.get("kubernetesWrapperConfigMap", "").trim();
        String kafkaSecret = Config.get("kubernetesKafkaSecret", "").trim();
        String kafkaCa = Config.get("kubernetesKafkaCaSecret", "").trim();
        String pullPolicy = Config.get("kubernetesImagePullPolicy", "").trim();
        List<EnvVar> environment = new ArrayList<>();
        Map.of(
            "SCENARIO_ID", scenarioId, "INSTANCE_ID", instanceId, "COMPONENT_TYPE", type,
            "TASK_ID", scenarioId, "TASK_DIR", taskDir,
            "RESOURCES_DIR", workingResources, "RESULTS_DIR", resultsDir,
            "KAFKA_BROKER", Config.get(Config.KAFKA_BROKER),
            "SCHEMA_REGISTRY", Config.get(Config.SCHEMA_REGISTRY)
        ).forEach((name, value) -> environment.add(new EnvVar(name, value, null)));
        environment.add(new EnvVar("CHANNEL_ORCHESTRATION", Config.get(Config.CHANNEL_ORCHESTRATION), null));
        environment.add(new EnvVar("CHANNEL_INTERACTION", Config.get(Config.CHANNEL_INTERACTION), null));
        environment.add(new EnvVar("CHANNEL_PROVISION", Config.get(Config.CHANNEL_PROVISION), null));
        Map<String, String> labels = Map.of("app", "simulation-wrapper", ATTEMPT_LABEL, attemptId);

        PodSpecBuilder pod = new PodSpecBuilder()
            .withAutomountServiceAccountToken(false)
            .withRestartPolicy("Never")
            .addNewVolume().withName(DATA_VOLUME)
                .withNewPersistentVolumeClaim().withClaimName(claim).endPersistentVolumeClaim()
            .endVolume()
            .addNewVolume().withName("work").withNewEmptyDir().endEmptyDir().endVolume()
            .addNewInitContainer()
                .withName("copy-inputs").withImage("busybox:1.36")
                .withCommand("sh", "-ec", "mkdir -p /work/resources && cp -R /input/. /work/resources/")
                .addNewVolumeMount().withName(DATA_VOLUME).withMountPath("/input")
                    .withSubPath("resources/" + scenarioId).withReadOnly(true).endVolumeMount()
                .addNewVolumeMount().withName("work").withMountPath("/work").endVolumeMount()
            .endInitContainer();
        var wrapper = pod.addNewContainer().withName("wrapper").withImage(image)
            .withImagePullPolicy(pullPolicy.isEmpty() ? "IfNotPresent" : pullPolicy)
            .withArgs(scenarioId, instanceId, scenarioId)
            .addAllToEnv(environment)
            .withNewSecurityContext().withAllowPrivilegeEscalation(false)
                .withNewCapabilities().addToDrop("ALL").endCapabilities().endSecurityContext()
            .addNewVolumeMount().withName(DATA_VOLUME).withMountPath(taskDir)
                .withSubPath("resources/" + scenarioId).withReadOnly(true).endVolumeMount()
            .addNewVolumeMount().withName(DATA_VOLUME).withMountPath(resultsDir)
                .withSubPath("results/" + scenarioId).endVolumeMount()
            .addNewVolumeMount().withName("work").withMountPath("/work").endVolumeMount();
        if (!command.isEmpty()) wrapper.withCommand(command);
        if (!configMap.isEmpty()) {
            pod.addNewVolume().withName(CONFIG_VOLUME).withNewConfigMap().withName(configMap).endConfigMap().endVolume();
            wrapper.addNewVolumeMount().withName(CONFIG_VOLUME).withMountPath("/app/config.properties")
                .withSubPath("config.properties").withReadOnly(true).endVolumeMount();
        }
        if (!kafkaSecret.isEmpty()) {
            wrapper.addNewEnvFrom().withNewSecretRef().withName(kafkaSecret).endSecretRef().endEnvFrom();
        }
        if (!kafkaCa.isEmpty()) {
            pod.addNewVolume().withName("kafka-ca").withNewSecret().withSecretName(kafkaCa).endSecret().endVolume();
            wrapper.addNewVolumeMount().withName("kafka-ca").withMountPath("/run/kafka").withReadOnly(true).endVolumeMount();
        }
        wrapper.endContainer();

        return new JobBuilder()
            .withNewMetadata().withName(jobName).withNamespace(namespace).withLabels(labels).endMetadata()
            .withNewSpec()
                .withBackoffLimit(0)
                .withActiveDeadlineSeconds(Math.max(1, TimeUnit.MILLISECONDS.toSeconds(ScenarioManager.getMaxAge())))
                .withTtlSecondsAfterFinished(600)
                .withNewTemplate()
                    .withNewMetadata().withLabels(labels).endMetadata()
                    .withSpec(pod.build())
                .endTemplate()
            .endSpec().build();
    }

    @Override
    public void run() {
        try (KubernetesClient client = new KubernetesClientBuilder().withConfig(new ConfigBuilder()
                .withConnectionTimeout(REQUEST_TIMEOUT_MS).withRequestTimeout(REQUEST_TIMEOUT_MS)
                .withRequestRetryBackoffLimit(0).build()).build()) {
            var jobs = client.batch().v1().jobs().inNamespace(namespace);
            try {
                if (cancelled) return;
                jobs.resource(createJobSpec()).create();
                started = true;
                running = true;
                startup.countDown();
                while (!cancelled) {
                    Job job = jobs.withName(jobName).get();
                    if (job == null) throw new IllegalStateException("Kubernetes Job disappeared: " + jobName);
                    Integer result = terminalExitCode(job);
                    if (result != null) {
                        exitCode = result;
                        return;
                    }
                    Thread.sleep(POLL_MS);
                }
            } catch (InterruptedException e) {
                cancelled = true;
            } finally {
                if (exitCode == -1) stopJob(client);
            }
        } catch (RuntimeException e) {
            logger.error("Could not run Kubernetes Job " + jobName, e);
        } finally {
            if (exitCode == -1) exitCode = cancelled ? 124 : 1;
            running = false;
            startup.countDown();
        }
    }

    static Integer terminalExitCode(Job job) {
        if (job.getStatus() == null || job.getStatus().getConditions() == null) return null;
        for (JobCondition condition : job.getStatus().getConditions()) {
            if (!"True".equals(condition.getStatus())) continue;
            if ("Complete".equals(condition.getType())) return 0;
            if ("Failed".equals(condition.getType())) {
                return "DeadlineExceeded".equals(condition.getReason()) ? 124 : 1;
            }
        }
        return null;
    }

    private void stopJob(KubernetesClient client) {
        var resource = client.batch().v1().jobs().inNamespace(namespace).withName(jobName);
        try {
            Job job = resource.get();
            // A failed create can mean an existing Job or an accepted request whose response was lost.
            if (job == null || !Objects.equals(attemptId, job.getMetadata().getLabels().get(ATTEMPT_LABEL))) return;
            resource.withPropagationPolicy(DeletionPropagation.FOREGROUND).delete();
            long deadline = System.nanoTime() + TimeUnit.MILLISECONDS.toNanos(STOP_TIMEOUT_MS);
            while (System.nanoTime() < deadline) {
                if (resource.get() == null) return;
                Thread.sleep(POLL_MS);
            }
            logger.warn("Could not confirm termination of Kubernetes Job " + jobName);
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
        } catch (RuntimeException e) {
            logger.warn("Could not stop Kubernetes Job " + jobName, e);
        }
    }

    @Override
    public boolean awaitStartup(long timeoutMs) throws InterruptedException {
        return startup.await(timeoutMs, TimeUnit.MILLISECONDS) && WrapperExecution.super.awaitStartup(timeoutMs);
    }

    @Override
    public void terminate() {
        cancelled = true;
    }

    @Override
    public boolean hasStartFailed() {
        return !started && startup.getCount() == 0;
    }

    @Override
    public boolean isRunning() {
        return running;
    }

    @Override
    public long getExitVal() {
        return exitCode;
    }
}
