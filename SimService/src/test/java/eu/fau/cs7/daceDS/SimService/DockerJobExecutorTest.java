package eu.fau.cs7.daceDS.SimService;

import static org.junit.Assert.*;
import static org.mockito.Mockito.*;

import java.nio.file.Files;
import java.util.Map;
import java.util.Properties;

import org.junit.After;
import org.junit.Before;
import org.junit.Rule;
import org.junit.Test;
import org.junit.rules.TemporaryFolder;
import org.mockito.ArgumentCaptor;

import com.github.dockerjava.api.DockerClient;
import com.github.dockerjava.api.async.ResultCallback;
import com.github.dockerjava.api.command.CreateContainerCmd;
import com.github.dockerjava.api.command.CreateContainerResponse;
import com.github.dockerjava.api.command.LogContainerCmd;
import com.github.dockerjava.api.exception.NotFoundException;
import com.github.dockerjava.api.model.AccessMode;
import com.github.dockerjava.api.model.Frame;
import com.github.dockerjava.api.model.HostConfig;
import com.github.dockerjava.api.model.StreamType;

import eu.fau.cs7.daceDS.Component.Config;
import eu.fau.cs7.daceDS.Kafka.ProducerImplKafka;
import eu.fau.cs7.daceDS.datamodel.Scenario;

public class DockerJobExecutorTest {
    @Rule public TemporaryFolder tmp = new TemporaryFolder();
    private final DockerClient docker = mock(DockerClient.class, RETURNS_DEEP_STUBS);
    private final CreateContainerCmd create = mock(CreateContainerCmd.class, RETURNS_SELF);
    private Scenario scenario = ScenarioManagerTest.scenario("grid", "pw0", "pandapowerWrapper");
    private Properties config, saved;
    private WrapperLauncher launcher;

    @Before
    public void configure() throws Exception {
        config = ScenarioManagerTest.configProps();
        saved = (Properties) config.clone();
        config.setProperty("executor", "docker");
        config.setProperty("dockerNetwork", "test_default");
        config.setProperty("dockerDataRoot", "/host/data");
        config.setProperty("dockerWrapper.pandapowerwrapper.image", "test/pandapower:local");
        config.setProperty(Config.DIR_ROOT, tmp.getRoot().getPath());
        config.setProperty(Config.LOG_DIR, tmp.newFolder("logs").getPath());
        tmp.newFolder("resources");
        launcher = DockerJobExecutor.launcher(() -> docker);
        when(docker.createContainerCmd("test/pandapower:local")).thenReturn(create);
        var response = new CreateContainerResponse();
        response.setId("owned");
        when(create.exec()).thenReturn(response);
        var logs = mock(LogContainerCmd.class, RETURNS_SELF);
        when(docker.logContainerCmd("owned")).thenReturn(logs);
        doAnswer(call -> {
            ResultCallback<Frame> callback = call.getArgument(0);
            callback.onNext(new Frame(StreamType.STDOUT, "finished".getBytes()));
            callback.onComplete();
            return callback;
        }).when(logs).exec(any());
    }

    @After
    public void restoreConfig() {
        config.clear();
        config.putAll(saved);
    }

    private WrapperExecution job() {
        return launcher.create(scenario, "pandapowerWrapper", "pw0");
    }

    @Test
    public void selectsDockerAndRejectsUnknownImagesAndUnsafeDirectories() {
        assertTrue(WrapperLauncher.configured().create(scenario, "pandapowerWrapper", "pw0")
            instanceof DockerJobExecutor);
        assertThrows(IllegalArgumentException.class, () -> launcher.create(scenario, "unknown", "pw0"));
        assertThrows(IllegalArgumentException.class, () -> launcher.create(scenario, "pandapowerWrapper", ".."));
        scenario.setScenarioID("..");
        assertThrows(IllegalArgumentException.class, this::job);
    }

    @Test
    public void mountsOnlyInputsAndScenarioResultsAndPreservesLogs() throws Exception {
        var job = job();
        when(docker.inspectContainerCmd("owned").exec().getState().getExitCodeLong()).thenReturn(0L);
        job.start();
        job.join(5000);
        assertTrue(job.awaitStartup(100));
        assertEquals(0, job.getExitVal());
        verify(create).withCmd("grid", "pw0");
        var results = tmp.getRoot().toPath().resolve("results/grid");
        verify(create).withUser(Files.getAttribute(results, "unix:uid") + ":" + Files.getAttribute(results, "unix:gid"));
        var host = ArgumentCaptor.forClass(HostConfig.class);
        verify(create).withHostConfig(host.capture());
        assertEquals("test_default", host.getValue().getNetworkMode());
        var mounts = host.getValue().getBinds();
        assertEquals(2, mounts.length);
        assertEquals("/host/data/resources", mounts[0].getPath());
        assertEquals(AccessMode.ro, mounts[0].getAccessMode());
        assertEquals("/host/data/results/grid", mounts[1].getPath());
        assertEquals("/app/_data/results/grid", mounts[1].getVolume().getPath());
        assertEquals(AccessMode.rw, mounts[1].getAccessMode());
        assertEquals("finished", Files.readString(tmp.getRoot().toPath().resolve("logs/grid/pw0.run.log")));
        verify(docker.removeContainerCmd("owned").withForce(true)).exec();
    }

    @Test
    public void distinguishesEarlyFailureFromLaterNonzeroExit() throws Exception {
        var state = docker.inspectContainerCmd("owned").exec().getState();
        when(state.getExitCodeLong()).thenReturn(7L);
        var early = job();
        early.start();
        early.join(5000);
        assertFalse(early.awaitStartup(100));
        assertTrue(early.hasStartFailed());
        when(state.getRunning()).thenReturn(true, false);
        var late = job();
        late.start();
        assertTrue(late.awaitStartup(3000));
        late.join(5000);
        assertFalse(late.hasStartFailed());
        assertEquals(7, late.getExitVal());
    }

    @Test
    public void failedCreateNeverDeletesAnotherAttempt() throws Exception {
        when(create.exec()).thenThrow(new IllegalStateException("name collision"));
        when(docker.inspectContainerCmd(anyString()).exec().getConfig().getLabels())
            .thenReturn(Map.of("dacedsx.attempt", "other"));
        var job = job();
        job.start();
        job.join(5000);
        assertTrue(job.hasStartFailed());
        verify(docker, never()).removeContainerCmd(any());
        verify(docker, never()).stopContainerCmd(any());
    }

    @Test
    public void failedStartRemovesCreatedContainer() throws Exception {
        when(docker.startContainerCmd("owned").exec()).thenThrow(new NotFoundException("missing network"));
        var job = job();
        job.start();
        job.join(5000);
        assertTrue(job.hasStartFailed());
        verify(docker.removeContainerCmd("owned").withForce(true)).exec();
    }

    @Test
    public void cancellationStopsAndRemovesRunningContainer() throws Exception {
        when(docker.inspectContainerCmd("owned").exec().getState().getRunning()).thenReturn(true);
        var job = job();
        job.start();
        assertTrue(job.awaitStartup(3000));
        job.terminate();
        job.join(5000);
        assertFalse(job.isAlive());
        assertEquals(124, job.getExitVal());
        verify(docker.stopContainerCmd("owned").withTimeout(2)).exec();
        verify(docker.removeContainerCmd("owned").withForce(true)).exec();
    }

    @Test
    public void failedSiblingStartupCancelsLaunchedWrapper() {
        when(docker.inspectContainerCmd("owned").exec().getState().getRunning()).thenReturn(true);
        scenario = ScenarioInstanceExecutorTest.scenario("pw0", "pandapowerWrapper", "bad", "unknown");
        var runner = new ScenarioInstanceExecutor(scenario, launcher);
        assertFalse(runner.instantiateScenario());
        assertFalse(runner.threads.get("pw0").isAlive());
        assertEquals(124, runner.threads.get("pw0").getExitVal());
    }

    @Test
    public void cancellationDuringCreationRemovesOnlyTheNewContainer() throws Exception {
        var job = job();
        when(create.exec()).thenAnswer(call -> {
            job.terminate();
            var response = new CreateContainerResponse();
            response.setId("owned");
            return response;
        });
        job.start();
        job.join(5000);
        assertFalse(job.awaitStartup(100));
        assertEquals(124, job.getExitVal());
        verify(docker, never()).startContainerCmd(anyString());
        verify(docker.removeContainerCmd("owned").withForce(true)).exec();
    }

    @Test
    public void unavailableDaemonReleasesTheStartupWaiter() throws Exception {
        var job = DockerJobExecutor.launcher(() -> { throw new IllegalStateException("daemon offline"); })
                .create(scenario, "pandapowerWrapper", "pw0");
        job.start();
        job.join(5000);
        assertFalse(job.awaitStartup(100));
        assertTrue(job.hasStartFailed());
        assertEquals(1, job.getExitVal());
    }

    @Test
    @SuppressWarnings("unchecked")
    public void scenarioDeadlineStopsTheContainerAndFailsTheRun() {
        config.setProperty(Config.REQUEST_MAX_AGE, "60000");
        config.setProperty(Config.SCENARIO_MAX_AGE, "1");
        config.setProperty(Config.CHANNEL_PROVISION, "provision.simulation");
        config.setProperty(Config.TOPIC_SCENARIO, "scenario");
        scenario.setScenarioID("docker-timeout");
        when(docker.inspectContainerCmd("owned").exec().getState().getRunning()).thenReturn(true);
        try (var producers = mockConstruction(ProducerImplKafka.class, (writer, context) ->
                when(writer.publish(anyString(), same(scenario), eq(0L))).thenReturn(true))) {
            assertEquals(0, ScenarioManager.addScenarioRun(scenario, System.currentTimeMillis(), launcher));
            // The one-second wrapper startup check already exceeds the one-millisecond limit.
            assertEquals(1, ScenarioManager.monitorRunningScenarios());
            assertTrue(ScenarioManager.cleanTerminatedScenarios().contains("docker-timeout"));
            assertFalse(ScenarioManager.getRunResult("docker-timeout").succeeded());
            verify(docker.removeContainerCmd("owned").withForce(true)).exec();
        } finally {
            ScenarioManager.killScenario("docker-timeout");
        }
    }
}
