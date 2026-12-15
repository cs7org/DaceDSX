package eu.fau.cs7.daceDS.SimService;

import eu.fau.cs7.daceDS.Component.Config;
import eu.fau.cs7.daceDS.datamodel.Scenario;

@FunctionalInterface
interface WrapperLauncher {
    WrapperExecution create(Scenario scenario, String type, String instanceId);

    static WrapperLauncher process() {
        return (scenario, type, id) -> new ExecutorThread(
            Config.get(Config.EXECUTABLES_ROOT), Config.get(Config.LOG_DIR), type, id, scenario);
    }

    static WrapperLauncher configured() {
        String executor = Config.get("executor", "process").trim();
        if (executor.isEmpty() || executor.equals("process")) return process();
        if (executor.equals("kubernetes")) return KubernetesJobExecutor.launcher();
        if (executor.equals("docker")) return DockerJobExecutor.launcher();
        throw new IllegalArgumentException("Invalid SimService executor: " + executor);
    }
}
