package eu.fau.cs7.daceDS.SimService;

import eu.fau.cs7.daceDS.datamodel.Scenario;

@FunctionalInterface
interface WrapperLauncher {
    WrapperExecution create(Scenario scenario, String type, String instanceId);
}
