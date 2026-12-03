package eu.fau.cs7.daceDS.SimService;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

import java.util.List;
import java.util.Properties;
import org.junit.Test;

import eu.fau.cs7.daceDS.Component.Config;
import eu.fau.cs7.daceDS.datamodel.Scenario;
import io.fabric8.kubernetes.api.model.batch.v1.Job;
import io.fabric8.kubernetes.api.model.batch.v1.JobBuilder;
import io.fabric8.kubernetes.client.utils.Serialization;

public class KubernetesJobExecutorTest {
    @Test
    public void buildsJobForStandaloneScenarioWithScopedStorage() throws Exception {
        Properties config = ScenarioInstanceExecutorTest.setStatic(Config.class, "prop", Properties.class);
        Properties saved = (Properties) config.clone();
        try {
            config.setProperty("executor", "kubernetes");
            config.setProperty("kubernetesNamespace", "sim");
            config.setProperty("kubernetesVolumeClaim", "sim-data");
            config.setProperty("kubernetesWrapper.pandapowerwrapper.image", "test/pandapower:1");
            config.setProperty("kubernetesWrapper.pandapowerwrapper.command", "python,/app/pandapowerWrapper.py");
            config.setProperty("kubernetesWrapperConfigMap", "sim-config");
            config.setProperty("kubernetesKafkaSecret", "kafka-client");
            config.setProperty("kubernetesKafkaCaSecret", "kafka-ca");
            config.setProperty("kubernetesImagePullPolicy", "Never");
            config.setProperty(Config.SCENARIO_MAX_AGE, "90000");

            Scenario scenario = new Scenario();
            scenario.setScenarioID("example-grid");
            var execution = (KubernetesJobExecutor) WrapperLauncher.configured()
                .create(scenario, "pandapowerWrapper", "wrapper0");
            Job job = execution.createJobSpec();
            assertEquals(job.getMetadata().getName(), Serialization.unmarshal(Serialization.asJson(job), Job.class)
                .getMetadata().getName());
            var pod = job.getSpec().getTemplate().getSpec();
            var wrapper = pod.getContainers().get(0);

            assertEquals("sim", job.getMetadata().getNamespace());
            assertEquals(Long.valueOf(90), job.getSpec().getActiveDeadlineSeconds());
            assertFalse(pod.getAutomountServiceAccountToken());
            assertEquals("sim-data", pod.getVolumes().get(0).getPersistentVolumeClaim().getClaimName());
            assertEquals("test/pandapower:1", wrapper.getImage());
            assertEquals("Never", wrapper.getImagePullPolicy());
            assertEquals(List.of("python", "/app/pandapowerWrapper.py"), wrapper.getCommand());
            assertEquals(List.of("example-grid", "wrapper0", "example-grid"), wrapper.getArgs());
            assertTrue(wrapper.getVolumeMounts().stream().anyMatch(m ->
                "resources/example-grid".equals(m.getSubPath()) && Boolean.TRUE.equals(m.getReadOnly())));
            assertTrue(wrapper.getVolumeMounts().stream().anyMatch(m -> "results/example-grid".equals(m.getSubPath())));
            assertTrue(pod.getVolumes().stream().anyMatch(v -> "wrapper-config".equals(v.getName())));
            assertTrue(pod.getVolumes().stream().anyMatch(v -> "kafka-ca".equals(v.getName())));
            assertEquals("kafka-client", wrapper.getEnvFrom().get(0).getSecretRef().getName());
        } finally {
            config.clear();
            config.putAll(saved);
        }
    }

    @Test
    public void usesTerminalJobConditionsForOutcome() {
        Job pending = new JobBuilder().withNewStatus().withFailed(1).endStatus().build();
        assertNull(KubernetesJobExecutor.terminalExitCode(pending));
        assertEquals(Integer.valueOf(0), KubernetesJobExecutor.terminalExitCode(terminalJob("Complete", null)));
        assertEquals(Integer.valueOf(1), KubernetesJobExecutor.terminalExitCode(terminalJob("Failed", "BackoffLimitExceeded")));
        assertEquals(Integer.valueOf(124), KubernetesJobExecutor.terminalExitCode(terminalJob("Failed", "DeadlineExceeded")));
    }

    private Job terminalJob(String type, String reason) {
        return new JobBuilder().withNewStatus().addNewCondition()
            .withType(type).withStatus("True").withReason(reason)
            .endCondition().endStatus().build();
    }
}
