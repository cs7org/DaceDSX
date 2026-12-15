/*
MIT License

Copyright 2021 Moritz Gütlein

This code was originally published under the Apache 2.0 License (http://www.apache.org/licenses/LICENSE-2.0) in 2021.
In 2025, it has been relicensed under the MIT License (https://choosealicense.com/licenses/mit/) with the explicit permission of all copyright holders.
*/
package eu.fau.cs7.daceDS.SimService;
import java.util.HashMap;
import java.util.concurrent.TimeUnit;
import java.util.Map.Entry;
import java.util.StringJoiner;
import java.util.function.BooleanSupplier;

import org.apache.log4j.Logger;

import eu.fau.cs7.daceDS.Component.Config;
import eu.fau.cs7.daceDS.Kafka.ProducerImplKafka;
import eu.fau.cs7.daceDS.datamodel.BB;
import eu.fau.cs7.daceDS.datamodel.Projector;
import eu.fau.cs7.daceDS.datamodel.Scenario;
import eu.fau.cs7.daceDS.datamodel.Translator;


/**
 * A ScenarioRunner thread spawns several other related threads that are used
 * for the execution of further processes and waits for them to finish.
 * 
 * @author guetlein
 */
public class ScenarioInstanceExecutor extends Thread{


	private final WrapperLauncher launcher;
	private static final long STARTUP_TIMEOUT_MS = 30_000;
	private Scenario scenario;
	private String scenarioID;
	private String kafkaID;
	private volatile boolean cancelled;
	private long startTime = -1;
	private RunResult result;
	
	//Each thread executes one instance and hold its status
	final HashMap<String, WrapperExecution> threads = new HashMap<>();

	static Logger logger  = Logger.getLogger(ScenarioInstanceExecutor.class.getName());

	public ScenarioInstanceExecutor(Scenario scenario, boolean debug) {
		this(scenario, WrapperLauncher.process());
	}

	ScenarioInstanceExecutor(Scenario scenario, WrapperLauncher launcher) {
		this.scenario = scenario;
		this.scenarioID = scenario.getScenarioID().toString();
		this.kafkaID = scenario.getScenarioID()+ScenarioInstanceExecutor.class.getName();
		this.launcher = launcher;
	}

	public void run() {
		
		logger.info("ScenarioRunnerThread is started for " + scenarioID);
		
		
		boolean interrupted = false;
		for(WrapperExecution t : threads.values()) {
			while (t.isAlive()) {
				try {
					t.join();
				} catch (InterruptedException e) {
					interrupted = true;
					kill();
				}
			}
		}
		result = describeTermination();
		if (interrupted) Thread.currentThread().interrupt();

		logger.info("ScenarioRunnerThread is exiting for " + scenarioID);
	}

	/** Status line for the end of the scenario, naming instances that failed to start or exited non-zero. */
	private RunResult describeTermination() {
		StringJoiner failed = new StringJoiner(", ");
		for(Entry<String, WrapperExecution> entry : threads.entrySet()) {
			WrapperExecution t = entry.getValue();
			if(t.hasStartFailed()) failed.add(entry.getKey() + " (start failed)");
			else if(t.getExitVal() != 0) failed.add(entry.getKey() + " (exit " + t.getExitVal() + ")");
		}
		String message = scenarioID + " was terminated.";
		if (failed.length() > 0) message += " Failed instances: " + failed;
		return new RunResult(!cancelled && failed.length() == 0, message);
	}

	RunResult getRunResult() {
		return result;
	}

	public String getTerminationStatus() {
		return result == null ? null : result.message();
	}
	
	//run tools, provide resources and so on
	public boolean instantiateScenario() {
		return instantiateScenario(() -> true);
	}

	boolean instantiateScenario(BooleanSupplier resourcePublisher) {
		
		startTime = System.currentTimeMillis();

		/* Start requested simulators and translators */
		try {
			executeInstances();
			Thread.sleep(Config.DEFAULT_WAIT_MS);
			long deadline = System.nanoTime() + TimeUnit.MILLISECONDS.toNanos(STARTUP_TIMEOUT_MS);
			for (Entry<String, WrapperExecution> entry : threads.entrySet()) {
				long remainingMs = TimeUnit.NANOSECONDS.toMillis(deadline - System.nanoTime());
				if (!entry.getValue().awaitStartup(Math.max(0, remainingMs))) {
					logger.error(entry.getKey() + " failed to start for " + scenarioID);
					stopAfterFailedStartup();
					return false;
				}
			}

			if (!resourcePublisher.getAsBoolean()) {
				logger.error("Resource publication failed for " + scenarioID);
				stopAfterFailedStartup();
				return false;
			}

			// Publish the scenario for wrappers and acknowledge the CLI submission.
			ProducerImplKafka<Scenario> writer = new ProducerImplKafka<>(kafkaID);
			writer.init();
			try {
				if (writer.publish(Config.getProvisionTopic(scenarioID, Config.get(Config.TOPIC_SCENARIO)),
						scenario, 0)) return true;
			} finally {
				writer.close();
			}
		} catch (InterruptedException e) {
			Thread.currentThread().interrupt();
		} catch (RuntimeException e) {
			logger.error("Could not initialize scenario " + scenarioID, e);
		}
		stopAfterFailedStartup();
		return false;
	}

	private void stopAfterFailedStartup() {
		kill();
		long deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(10);
		try {
			for (WrapperExecution execution : threads.values()) {
				long remainingMs = TimeUnit.NANOSECONDS.toMillis(deadline - System.nanoTime());
				if (remainingMs > 0) execution.join(remainingMs);
			}
		} catch (InterruptedException e) {
			Thread.currentThread().interrupt();
		}
	}

	void executeInstances() {
		logger.info("Running scenario " + scenario.getScenarioID());
		logger.info("No. of trafficsims: " + scenario.getBuildingBlocks().size());
		
		for(BB sim : scenario.getBuildingBlocks()) {
			launch(sim.getType().toString(), sim.getInstanceID().toString());
		}
		
		for(Projector proj : scenario.getProjectors()) {
			launch("Projectors/" + proj.getType(), proj.getProjectorID().toString());
		}		

		for(Translator trans : scenario.getTranslators()) {
			launch("Translators/" + trans.getType(), trans.getTranslatorID().toString());
		}
		
	}

	private void launch(String type, String id) {
		if (threads.containsKey(id)) throw new IllegalArgumentException("Duplicate wrapper instance ID: " + id);
		WrapperExecution execution = launcher.create(scenario, type, id);
		threads.put(id, execution);
		execution.start();
	}
	

	public void printStatus() {
		logger.info("\nScenarioInstanceExector "+scenarioID+", cancelled="+cancelled+", there are "+threads.size()+" threads:");
		for(Entry<String, WrapperExecution> entry : threads.entrySet()) {
			logger.info(entry.getKey()+": running="+entry.getValue().isRunning()+", exitCode="+entry.getValue().getExitVal());
		}
	}
	
	public long getAge() {
		return System.currentTimeMillis() - startTime;
	}
	
	public void kill() {
		cancelled = true;
		for(WrapperExecution execution : threads.values()) {
			execution.terminate();
		}
	}
}
