/*
MIT License

Copyright 2021 Moritz Gütlein

This code was originally published under the Apache 2.0 License (http://www.apache.org/licenses/LICENSE-2.0) in 2021.
In 2025, it has been relicensed under the MIT License (https://choosealicense.com/licenses/mit/) with the explicit permission of all copyright holders.
*/
package eu.fau.cs7.daceDS.SimService;

import java.io.File;
import java.io.IOException;
import java.nio.file.Files;
import java.util.Arrays;
import java.util.List;
import java.util.concurrent.TimeUnit;
import org.apache.log4j.Logger;

import eu.fau.cs7.daceDS.Component.Config;
import eu.fau.cs7.daceDS.datamodel.Scenario;


/**
 * Used for the execution of a process (i.e. simulator).
 * 
 * @author guetlein
 */
public class ExecutorThread extends Thread{

	Scenario scenario;
	String basePath;
	File logFile;
	List<String> callCmd;
	List<String> killCmd;
	String type;
	String id;
	Process proc = null;
	//read by other threads while this one runs
	volatile long pid = -1;
	volatile boolean running = false;
	volatile boolean startFailed = false;
	volatile boolean terminated = false;
	private final Object startLock = new Object();
	static final long TERMINATE_WAIT_MS = 5000;
	volatile int exitVal = -1;

	Logger logger = Logger.getLogger(ExecutorThread.class.getName());
	
	ExecutorThread(String basePath, String logDir, String type, String id, Scenario scenario){
		this.basePath  = basePath;
		//one folder per scenario: <logDir>/<scenarioID>/<instanceID>.run.log
		this.logFile  = new File(new File(logDir, scenario.getScenarioID().toString()), id + ".run.log");
		this.scenario  = scenario;
		this.type = type;
		this.id = id;
		logger  = Logger.getLogger(ExecutorThread.class.getName()+"."+type+"."+id);		
		callCmd = Arrays.asList(basePath+"/"+type+"/"+Config.EXECUTABLE, scenario.getScenarioID().toString(), id);
		killCmd = Arrays.asList(basePath+"/"+type+"/"+Config.EXECUTABLE_KILL, scenario.getScenarioID().toString(), id);
	}
	
	
	public void runKillScript() {
		logger.info("Killstring is: " + killCmd);
		Process proc = null;
		try {
			proc = new ProcessBuilder(killCmd).redirectErrorStream(true).redirectOutput(ProcessBuilder.Redirect.appendTo(logFile)).start();
			long exitVal = proc.waitFor();
			logger.info(id + ": Exit value: " + exitVal);
		} catch (IOException | InterruptedException e) {
			if(proc != null) proc.destroyForcibly();
		}
	}
	
	//todo: very prototypical
	public void run() {
		logger.info("Callstring is: " + callCmd);
		try {
			synchronized(startLock) {
				//terminate() came first: nothing to start
				if(terminated) return;
				try {
					//child output is never read, so send it to a file instead of a pipe that fills up
					Files.createDirectories(logFile.getParentFile().toPath());
					proc = new ProcessBuilder(callCmd).redirectErrorStream(true).redirectOutput(logFile).start();
					running = true;
				} catch (IOException e) {
					startFailed = true;
					throw e;
				}
			}
			pid = proc.pid();
			
			exitVal = proc.waitFor();
			
			running = false;
			logger.info(id + ": Exit value: " + exitVal);
		} catch (IOException | InterruptedException e) {
			if(proc != null) proc.destroyForcibly();
			logger.error(callCmd + " --> Process exception: " + e.getLocalizedMessage());
			running = false;
		}
		runKillScript();
	}

	public void terminate() {
		requestTermination();
		awaitTermination(TERMINATE_WAIT_MS);
	}

	/** Sends SIGTERM, or keeps a process that does not exist yet from being started. */
	void requestTermination() {
		synchronized(startLock) {
			//not started yet: run() must not start the process anymore
			if(proc == null) {
				if(!startFailed) terminated = true;
				return;
			}
		}
		//a process that already exited keeps its own exit value as the cause
		if(!running || !proc.isAlive()) return;
		terminated = true;
		proc.destroy();
	}

	/** Gives a process that was asked to terminate up to waitMs to exit and kills it after that. */
	void awaitTermination(long waitMs) {
		if(!terminated) return;
		Process p;
		synchronized(startLock) {
			p = proc;
		}
		if(p == null) return;
		try {
			if(p.waitFor(waitMs, TimeUnit.MILLISECONDS)) return;
		} catch (InterruptedException e) {
			logger.error(e.getLocalizedMessage());
		}
		logger.warn(id + ": did not exit after SIGTERM, killing");
		p.destroyForcibly();
	}
	
	public long getPID(){
		return pid;
	}
	public long getExitVal(){
		return exitVal;
	}
	public boolean hasStartFailed(){
		return startFailed;
	}
	public boolean wasTerminated(){
		return terminated;
	}
	public boolean isRunning(){
		return running;
	}
}
