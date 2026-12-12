package eu.fau.cs7.daceDS.SimService;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

import java.io.File;
import java.lang.reflect.Field;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Properties;

import org.junit.Before;
import org.junit.Rule;
import org.junit.Test;
import org.junit.rules.TemporaryFolder;

import eu.fau.cs7.daceDS.Component.Config;
import eu.fau.cs7.daceDS.datamodel.BB;
import eu.fau.cs7.daceDS.datamodel.Scenario;

public class ScenarioInstanceExecutorTest {

	@Rule
	public TemporaryFolder tmp = new TemporaryFolder();

	File root;

	@Before
	public void configureDirs() throws Exception {
		root = tmp.newFolder("root");
		setStatic(Config.class, "prop", Properties.class).setProperty(Config.EXECUTABLES_ROOT, root.getPath());
		setStatic(Config.class, "prop", Properties.class).setProperty(Config.LOG_DIR, tmp.newFolder("logs").getPath());
	}

	/** Tests run without config.properties; reach the package-private static state instead. */
	static <T> T setStatic(Class<?> owner, String field, Class<T> type) throws Exception {
		Field f = owner.getDeclaredField(field);
		f.setAccessible(true);
		return type.cast(f.get(null));
	}

	/** Scenario "sce" with building blocks given as instanceID/type pairs. */
	static Scenario scenario(String... instanceAndType) {
		Scenario s = new Scenario();
		s.setScenarioID("sce");
		List<BB> bbs = new ArrayList<>();
		for (int i = 0; i < instanceAndType.length; i += 2) {
			BB bb = new BB();
			bb.setInstanceID(instanceAndType[i]);
			bb.setType(instanceAndType[i + 1]);
			bbs.add(bb);
		}
		s.setBuildingBlocks(bbs);
		s.setProjectors(new ArrayList<>());
		s.setTranslators(new ArrayList<>());
		return s;
	}

	@Test
	public void missingLauncherAbortsScenarioAndTerminatesOthers() throws Exception {
		ExecutorThreadTest.fakeLauncher(root, "ok", "exec sleep 30\n");
		ScenarioInstanceExecutor exec = new ScenarioInstanceExecutor(scenario("ok0", "ok", "bad0", "missing"), false);

		assertFalse("scenario must not be acked", exec.instantiateScenario());

		assertTrue(exec.threads.get("bad0").hasStartFailed());
		ExecutorThread ok = exec.threads.get("ok0");
		ok.join(10000);
		assertFalse("running instance was not terminated", ok.isAlive());
	}

	@Test
	public void earlyNonZeroExitAbortsScenario() throws Exception {
		ExecutorThreadTest.fakeLauncher(root, "ok", "exec sleep 30\n");
		ExecutorThreadTest.fakeLauncher(root, "crash", "exit 127\n");
		ScenarioInstanceExecutor exec = new ScenarioInstanceExecutor(scenario("ok0", "ok", "crash0", "crash"), false);

		assertFalse("scenario must not be acked", exec.instantiateScenario());

		ExecutorThread ok = exec.threads.get("ok0");
		ok.join(10000);
		assertFalse("running instance was not terminated", ok.isAlive());
	}

	@Test
	public void killSignalsAllInstancesBeforeWaitingForAny() throws Exception {
		// notes SIGTERM in term.<instanceID> and keeps running
		ExecutorThreadTest.fakeLauncher(root, "stubborn", "trap 'touch \"" + root + "/term.$2\"' TERM\ntouch \"" + root + "/ready.$2\"\nwhile true; do sleep 0.1; done\n");
		Scenario sce = scenario("a0", "stubborn", "b0", "stubborn");
		ScenarioInstanceExecutor exec = new ScenarioInstanceExecutor(sce, false);
		exec.threads = exec.executeInstances(sce, false);
		List<ExecutorThread> instances = new ArrayList<>(exec.threads.values());
		for (int i = 0; i < 500 && !(new File(root, "ready.a0").exists() && new File(root, "ready.b0").exists()); i++) Thread.sleep(10);
		File a = new File(root, "term.a0"), b = new File(root, "term.b0");

		Thread killer = new Thread(exec::kill);
		killer.start();
		try {
			for (int i = 0; i < 300 && !(a.exists() && b.exists()); i++) Thread.sleep(10);

			assertTrue("an instance got SIGTERM only after another one was waited for", a.exists() && b.exists());
		} finally {
			killer.join(15000);
		}
		for (ExecutorThread t : instances) {
			t.join(2000);
			assertFalse("instance survived kill()", t.isAlive());
		}
	}

	@Test
	public void nonZeroExitWhileRunningTerminatesOtherInstances() throws Exception {
		ExecutorThreadTest.fakeLauncher(root, "ok", "exec sleep 30\n");
		ExecutorThreadTest.fakeLauncher(root, "late", "sleep 1; exit 3\n");
		Scenario sce = scenario("ok0", "ok", "late0", "late");
		ScenarioInstanceExecutor exec = new ScenarioInstanceExecutor(sce, false);
		exec.threads = exec.executeInstances(sce, false);
		ExecutorThread ok = exec.threads.get("ok0");
		for (int i = 0; i < 500 && ok.getPID() < 0; i++) Thread.sleep(10);

		try {
			exec.start();
			exec.join(10000);

			assertFalse("scenario kept running after an instance failed", exec.isAlive());
			assertFalse("running instance was not terminated", ok.isAlive());
			assertEquals("sce was terminated. Failed instances: late0 (exit 3)", exec.getTerminationStatus());
		} finally {
			ok.terminate();
		}
	}

	@Test
	public void zeroExitDoesNotTerminateOtherInstances() throws Exception {
		ExecutorThreadTest.fakeLauncher(root, "quick", "exit 0\n");
		ExecutorThreadTest.fakeLauncher(root, "slow", "sleep 2\n");
		Scenario sce = scenario("quick0", "quick", "slow0", "slow");
		ScenarioInstanceExecutor exec = new ScenarioInstanceExecutor(sce, false);
		exec.threads = exec.executeInstances(sce, false);
		ExecutorThread slow = exec.threads.get("slow0");

		exec.run();

		assertEquals(0, slow.getExitVal());
		assertFalse(slow.wasTerminated());
		assertEquals("sce was terminated.", exec.getTerminationStatus());
	}

	@Test
	public void terminationStatusNamesFailedInstances() throws Exception {
		ExecutorThreadTest.fakeLauncher(root, "ok", "exit 0\n");
		ExecutorThreadTest.fakeLauncher(root, "bad", "exit 3\n");
		Scenario sce = scenario("ok0", "ok", "bad0", "bad");
		ScenarioInstanceExecutor exec = new ScenarioInstanceExecutor(sce, false);

		exec.threads = exec.executeInstances(sce, false);
		exec.run();

		assertEquals("sce was terminated. Failed instances: bad0 (exit 3)", exec.getTerminationStatus());
	}

	@Test
	public void terminationStatusNamesStartFailure() throws Exception {
		ExecutorThreadTest.fakeLauncher(root, "ok", "exit 0\n");
		Scenario sce = scenario("ok0", "ok", "none0", "missing");
		ScenarioInstanceExecutor exec = new ScenarioInstanceExecutor(sce, false);

		exec.threads = exec.executeInstances(sce, false);
		exec.run();

		assertEquals("sce was terminated. Failed instances: none0 (start failed)", exec.getTerminationStatus());
	}

	@Test
	public void terminationStatusIsPlainWhenAllInstancesSucceed() throws Exception {
		ExecutorThreadTest.fakeLauncher(root, "ok", "exit 0\n");
		Scenario sce = scenario("ok0", "ok", "ok1", "ok");
		ScenarioInstanceExecutor exec = new ScenarioInstanceExecutor(sce, false);

		exec.threads = exec.executeInstances(sce, false);
		exec.run();

		assertEquals("sce was terminated.", exec.getTerminationStatus());
	}

	@Test
	@SuppressWarnings("unchecked")
	public void managerKeepsTerminationStatusOfCleanedScenario() throws Exception {
		ExecutorThreadTest.fakeLauncher(root, "bad", "exit 3\n");
		Scenario sce = scenario("bad0", "bad");
		ScenarioInstanceExecutor exec = new ScenarioInstanceExecutor(sce, false);
		exec.threads = exec.executeInstances(sce, false);
		exec.run();
		setStatic(ScenarioManager.class, "runningScenarioThreads", HashMap.class).put("sce", exec);

		assertEquals(List.of("sce"), ScenarioManager.cleanTerminatedScenarios());
		assertEquals("sce was terminated. Failed instances: bad0 (exit 3)", ScenarioManager.getTerminationStatus("sce"));
	}
}
