package example;

import static org.junit.Assert.*;
import static org.mockito.Mockito.*;

import java.util.ArrayList;
import java.util.List;
import java.util.UUID;
import java.util.function.BooleanSupplier;

import org.junit.Test;

import eu.fau.cs7.daceDS.Component.Config;
import eu.fau.cs7.daceDS.Kafka.ProducerImplKafka;
import eu.fau.cs7.daceDS.SimService.ExecutorThread;
import eu.fau.cs7.daceDS.SimService.RunResult;
import eu.fau.cs7.daceDS.SimService.ScenarioManager;
import eu.fau.cs7.daceDS.datamodel.BB;
import eu.fau.cs7.daceDS.datamodel.Scenario;

/** Exercise the public API from a consumer package without a broker or wrapper processes. */
public class SimServiceConsumerTest {
    private final String id = "consumer-" + UUID.randomUUID();
    private final List<String> events = new ArrayList<>();
    private boolean startupOk = true;
    private long exitCode;

    @Test
    public void publishesResourcesOnceBetweenStartupAndScenarioPublication() throws InterruptedException {
        int code = submit(() -> {
            events.add("resources");
            return true;
        });

        assertEquals(0, code);
        assertEquals(List.of("startup", "resources", "scenario"), events);
        assertNull(ScenarioManager.getRunResult(id));
        for (int attempt = 0; attempt < 500; attempt++) {
            if (ScenarioManager.cleanTerminatedScenarios().contains(id)) break;
            Thread.sleep(10);
        }
        RunResult result = ScenarioManager.getRunResult(id);
        assertNotNull("Run was not collected", result);
        assertTrue(result.succeeded());
        assertEquals(ScenarioManager.getTerminationStatus(id), result.message());
    }

    @Test
    public void failedResourceDeliveryStopsWrapperAndSkipsScenarioPublication() {
        assertEquals(3, submit(() -> {
            events.add("resources");
            return false;
        }));
        assertEquals(List.of("startup", "resources", "terminate"), events);
        assertNull(ScenarioManager.getRunResult(id));
    }

    @Test
    public void resourceExceptionAlsoStopsWrapperAndSkipsScenarioPublication() {
        assertEquals(3, submit(() -> {
            events.add("resources");
            throw new IllegalStateException("Mock resource delivery failed");
        }));
        assertEquals(List.of("startup", "resources", "terminate"), events);
    }

    @Test
    public void failedStartupSkipsCallback() {
        startupOk = false;
        assertEquals(3, submit(() -> {
            throw new AssertionError("Resource callback ran before successful startup");
        }));
        assertEquals(List.of("startup", "terminate"), events);
    }

    @Test
    public void successfulSubmissionCanStillProduceAFailedRun() {
        exitCode = 7;
        assertEquals(0, submit(() -> true));
        new ScenarioManager().waitForScenario(id);
        RunResult result = ScenarioManager.getRunResult(id);
        assertNotNull(result);
        assertFalse(result.succeeded());
        assertTrue(result.message().contains("grid0 (exit 7)"));
    }

    @SuppressWarnings("unchecked")
    private int submit(BooleanSupplier publishResources) {
        BB wrapper = new BB();
        wrapper.setInstanceID("grid0");
        wrapper.setType("grid");
        Scenario scenario = new Scenario();
        scenario.setScenarioID(id);
        scenario.setBuildingBlocks(List.of(wrapper));
        scenario.setProjectors(List.of());
        scenario.setTranslators(List.of());

        try (var config = mockStatic(Config.class);
             var wrappers = mockConstruction(ExecutorThread.class, (execution, context) -> {
                 when(execution.awaitStartup(anyLong())).thenAnswer(call -> {
                     events.add("startup");
                     return startupOk;
                 });
                 when(execution.getExitVal()).thenReturn(exitCode);
                 doAnswer(call -> events.add("terminate")).when(execution).terminate();
             });
             var producers = mockConstruction(ProducerImplKafka.class, (writer, context) ->
                 when(writer.publish("provision." + id + ".scenario", scenario, 0)).thenAnswer(call -> {
                     events.add("scenario");
                     return true;
                 }))) {
            config.when(() -> Config.get("executor", "process")).thenReturn("process");
            config.when(() -> Config.getLong(Config.REQUEST_MAX_AGE)).thenReturn(60_000L);
            config.when(() -> Config.get(Config.TOPIC_SCENARIO)).thenReturn("scenario");
            config.when(() -> Config.getProvisionTopic(id, "scenario")).thenReturn("provision." + id + ".scenario");

            int code = ScenarioManager.addScenarioRun(scenario, System.currentTimeMillis(), publishResources);
            verify(wrappers.constructed().get(0)).start();
            if (code == 3) assertTrue("Unexpected scenario producer", producers.constructed().isEmpty());
            return code;
        }
    }
}
