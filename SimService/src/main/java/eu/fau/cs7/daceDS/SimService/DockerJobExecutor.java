package eu.fau.cs7.daceDS.SimService;

import java.io.IOException;
import java.io.OutputStream;
import java.io.UncheckedIOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Duration;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.function.Supplier;

import org.apache.log4j.Logger;

import com.github.dockerjava.api.DockerClient;
import com.github.dockerjava.api.async.ResultCallback;
import com.github.dockerjava.api.command.CreateContainerCmd;
import com.github.dockerjava.api.exception.NotFoundException;
import com.github.dockerjava.api.model.AccessMode;
import com.github.dockerjava.api.model.Bind;
import com.github.dockerjava.api.model.Capability;
import com.github.dockerjava.api.model.Frame;
import com.github.dockerjava.api.model.HostConfig;
import com.github.dockerjava.api.model.Volume;
import com.github.dockerjava.core.DefaultDockerClientConfig;
import com.github.dockerjava.core.DockerClientImpl;
import com.github.dockerjava.httpclient5.ApacheDockerHttpClient;

import eu.fau.cs7.daceDS.Component.Config;
import eu.fau.cs7.daceDS.datamodel.Scenario;

/** One short-lived sibling container per wrapper, using the local Docker daemon. */
final class DockerJobExecutor extends Thread implements WrapperExecution {
    private static final Logger logger = Logger.getLogger(DockerJobExecutor.class);
    private static final String ATTEMPT = "dacedsx.attempt";
    private final String attempt = UUID.randomUUID().toString();
    private final CountDownLatch startup = new CountDownLatch(1);
    private final String scenarioId, instanceId, image, network, name;
    private final Path hostRoot, root;
    private final Supplier<DockerClient> clients;
    private volatile boolean cancelled, running, started;
    private volatile int exitCode = -1;

    static WrapperLauncher launcher() {
        return launcher(DockerJobExecutor::client);
    }

    static WrapperLauncher launcher(Supplier<DockerClient> clients) {
        String network = required("dockerNetwork", "DOCKER_NETWORK");
        Path host = Path.of(required("dockerDataRoot", "DOCKER_DATA_ROOT"));
        if (!host.isAbsolute()) throw new IllegalArgumentException("dockerDataRoot must be absolute");
        return (scenario, type, id) -> new DockerJobExecutor(scenario, type, id, network, host, clients);
    }

    private static String required(String key, String env) {
        String value = Config.get(key, "").trim();
        if (value.isEmpty() && env != null) value = System.getenv().getOrDefault(env, "").trim();
        if (value.isEmpty()) throw new IllegalArgumentException("Missing SimService setting: " + key);
        return value;
    }

    private DockerJobExecutor(Scenario scenario, String type, String id, String network, Path host,
                              Supplier<DockerClient> clients) {
        this.clients = clients;
        scenarioId = scenario.getScenarioID().toString();
        instanceId = id;
        for (String segment : List.of(scenarioId, id)) {
            if (!segment.matches("[A-Za-z0-9._-]+") || segment.equals(".") || segment.equals(".."))
                throw new IllegalArgumentException("Invalid Docker wrapper path: " + segment);
        }
        this.network = network;
        hostRoot = host;
        root = Path.of(Config.get(Config.DIR_ROOT, host.toString()));
        image = required("dockerWrapper." + type.toLowerCase(Locale.ROOT) + ".image", null);
        String key = network + "/" + scenarioId + "/" + id;
        name = "dacedsx-" + UUID.nameUUIDFromBytes(key.getBytes(StandardCharsets.UTF_8));
    }

    private static DockerClient client() {
        var config = DefaultDockerClientConfig.createDefaultConfigBuilder()
            .withDockerHost(Config.get("dockerHost", "unix:///var/run/docker.sock"))
            .withApiVersion("1.44").build();
        var http = new ApacheDockerHttpClient.Builder().dockerHost(config.getDockerHost())
            .connectionTimeout(Duration.ofSeconds(3)).responseTimeout(Duration.ofSeconds(5)).build();
        return DockerClientImpl.getInstance(config, http);
    }

    CreateContainerCmd createContainerSpec(DockerClient docker) throws IOException {
        // The daemon resolves bind sources on the host. SimService sees the same tree at rootDir.
        Path results = root.resolve("results").resolve(scenarioId);
        if (!Files.isDirectory(root.resolve("resources")) || Files.isSymbolicLink(root.resolve("resources"))
                || Files.isSymbolicLink(results.getParent()) || Files.isSymbolicLink(results))
            throw new IOException("Missing resources or unsafe Docker data directory under " + root);
        Files.createDirectories(results);
        HostConfig host = HostConfig.newHostConfig().withNetworkMode(network)
            .withCapDrop(Capability.ALL).withSecurityOpts(List.of("no-new-privileges"))
            .withBinds(new Bind(hostRoot.resolve("resources").toString(),
                                new Volume("/app/_data/resources"), AccessMode.ro),
                       new Bind(hostRoot.resolve("results").resolve(scenarioId).toString(),
                                new Volume("/app/_data/results/" + scenarioId), AccessMode.rw));
        // A wrapper with all capabilities dropped must own its bind-mounted output directory.
        String user = Files.getAttribute(results, "unix:uid") + ":" + Files.getAttribute(results, "unix:gid");
        return docker.createContainerCmd(image).withName(name).withHostConfig(host).withUser(user)
            .withLabels(Map.of(ATTEMPT, attempt, "dacedsx.scenario", scenarioId, "dacedsx.instance", instanceId))
            .withCmd(scenarioId, instanceId);
    }

    @Override
    public void run() {
        Thread shutdown = new Thread(() -> {
            terminate();
            try { join(15_000); } catch (InterruptedException e) { Thread.currentThread().interrupt(); }
        });
        try (DockerClient docker = clients.get()) {
            Runtime.getRuntime().addShutdownHook(shutdown);
            execute(docker);
        } catch (IOException | RuntimeException e) {
            logger.error("Docker wrapper failed: " + name, e);
        } finally {
            if (exitCode == -1) exitCode = cancelled ? 124 : 1;
            running = false;
            startup.countDown();
            try { Runtime.getRuntime().removeShutdownHook(shutdown); }
            catch (IllegalStateException ignored) { /* JVM is shutting down. */ }
        }
    }

    private void execute(DockerClient docker) throws IOException {
        if (cancelled) return;
        String id = null;
        try {
            var command = createContainerSpec(docker);
            if (cancelled) return;
            id = command.exec().getId();
            if (cancelled) return;
            docker.startContainerCmd(id).exec();
            logger.info("Started Docker wrapper " + scenarioId + "/" + instanceId + " container=" + id);
            while (!cancelled) {
                var state = docker.inspectContainerCmd(id).exec().getState();
                if (!Boolean.TRUE.equals(state.getRunning())) {
                    exitCode = Math.toIntExact(state.getExitCodeLong());
                    started = started || exitCode == 0;
                    return;
                }
                if (!started) {
                    started = running = true;
                    startup.countDown();
                }
                Thread.sleep(500);
            }
        } catch (InterruptedException e) {
            cancelled = true;
        } finally {
            running = false;
            if (cancelled) exitCode = 124;
            cleanup(docker, id);
        }
    }

    private void cleanup(DockerClient docker, String id) {
        try {
            if (id == null) {
                // A create response may have been lost, or another run may own this name.
                var found = docker.inspectContainerCmd(name).exec();
                var labels = found.getConfig().getLabels();
                if (labels == null || !attempt.equals(labels.get(ATTEMPT))) return;
                id = found.getId();
            }
            try {
                if (cancelled || exitCode == -1) docker.stopContainerCmd(id).withTimeout(2).exec();
            } catch (RuntimeException e) {
                logger.warn("Could not stop " + id + " gracefully", e);
            }
            try {
                saveLogs(docker, id);
            } finally {
                docker.removeContainerCmd(id).withForce(true).exec();
            }
        } catch (NotFoundException ignored) {
            // Already gone or creation failed.
        } catch (RuntimeException e) {
            logger.warn("Could not confirm Docker cleanup for " + name, e);
        }
    }

    private void saveLogs(DockerClient docker, String id) {
        Path dir = Path.of(Config.get(Config.LOG_DIR)).resolve(scenarioId);
        try {
            if (Files.isSymbolicLink(dir)) throw new IOException("Unsafe log directory " + dir);
            Files.createDirectories(dir);
            try (OutputStream out = Files.newOutputStream(dir.resolve(instanceId + ".run.log"),
                     java.nio.file.StandardOpenOption.CREATE, java.nio.file.StandardOpenOption.TRUNCATE_EXISTING,
                     java.nio.file.LinkOption.NOFOLLOW_LINKS);
                 var logs = new ResultCallback.Adapter<Frame>() {
                     @Override public void onNext(Frame frame) {
                         try { out.write(frame.getPayload()); }
                         catch (IOException e) { throw new UncheckedIOException(e); }
                     }
                 }) {
                docker.logContainerCmd(id).withStdOut(true).withStdErr(true).exec(logs);
                if (!logs.awaitCompletion(3, TimeUnit.SECONDS)) logger.warn("Log timeout for " + id);
            }
        } catch (IOException | RuntimeException e) {
            logger.warn("Could not collect Docker logs for " + id, e);
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
        }
    }

    @Override public boolean awaitStartup(long timeoutMs) throws InterruptedException {
        return startup.await(timeoutMs, TimeUnit.MILLISECONDS) && WrapperExecution.super.awaitStartup(timeoutMs);
    }
    @Override public void terminate() { cancelled = true; }
    @Override public boolean hasStartFailed() { return !started && startup.getCount() == 0; }
    @Override public boolean isRunning() { return running; }
    @Override public long getExitVal() { return exitCode; }
}
