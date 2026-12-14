import logging
import sys
import time
import configparser
import os

this_directory=os.path.dirname(os.path.abspath(__file__))

sys.path.append(this_directory+'/../PythonBaseWrapper/src/logic')
sys.path.append(this_directory+'/../PythonBaseWrapper/src/communication')
from TimeSync import TimeSync
from ResultDir import save_scenario
from KafkaConsumer import KafkaConsumer
from KafkaProducer import KafkaProducer
from pandapowerApi import pandapowerAPI

config = configparser.ConfigParser()
config.read('config.properties')
broker = config["general"]["kafkaBroker"]
registry = config["general"]["schemaRegistry"]
baseDir = "/daceDS/CarlaWrapper/tmp/"
energySchemaPath = this_directory+"/../AvroSchemas/Bus.avsc"

import json




class pandapowerWrapper():
    def __init__(self, scenarioID, instanceID):
        self.regexTopic = [r"^provision\.simulation\." + scenarioID + r"\.energy\.Bus"]
        self.topicPre = "provision.simulation." + scenarioID + ".energy."
        self.timeTopic = "orchestration.simulation." + scenarioID + ".sync"
        self.scetopic = ['provision.simulation.' + scenarioID + '.scenario']
        self.statusTopic = 'orchestration.simulation.' + scenarioID + '.status'
        self.restopic = ['provision.simulation.' + scenarioID + '.resource']
        self.other_instance_topics = []
        self.peers = {}

        self.kid = scenarioID + "." + instanceID
        self.scenarioID = scenarioID
        self.instanceID = instanceID
        self.adoptList = []
        self.parameters = []

        self.producer = KafkaProducer(broker, registry, self.kid, useAvro=True, schemaPath=energySchemaPath)
        self.statusProducer = KafkaProducer(broker, registry, self.kid, useAvro=False)
        self.jsonProducer = KafkaProducer(broker, registry, self.kid + "j", useAvro=False)
        self.consumer = None

        self.waitCounter = 0

        self.idMapping = {}
        # self.roadMapFile = None
        self.sim = None

        self.demoMode = False
        self.api = None

    def klog(self, msg):
        print("klog:", self.statusTopic, self.instanceID + ": " + msg)
        self.statusProducer.produce(self.statusTopic, self.instanceID + ": " + msg)

    def publishObservation(self, topic, value):
        # print("trying to publish on topic="+topic+": "+value)
        self.jsonProducer.produce(topic, value, timestamp=self.timeSync.currentLocalTime)

    def wait_for_scenario(self):
        self.klog("Waiting for scenario...")
        consumer = KafkaConsumer(broker, registry, self.scetopic, self.kid + ".sce")

        while True:
            msg = consumer.poll(1.0)
            if msg is None or msg.error():
                continue
            # self.klog(f"Received {msg}")
            scenario = msg.value()
            self.sce = scenario
            for block in self.sce['buildingBlocks']:
                if block['instanceID'] == self.instanceID:
                    self.sim = block
                    self.klog(f"Found config for {self.instanceID}")
                    break
            if self.sim:
                break
        consumer.stop()

    def get_resources(self):

        ##get resources
        for sim in self.sce['buildingBlocks']:
            if sim['instanceID'] != self.instanceID:
                self.other_instance_topics.append(self.topicPre +"Bus."+ sim['instanceID'])
                # buses the other instance couples at, see postStep in the api
                buses = {b.strip() for b in (sim.get('parameters') or {}).get('copy_buses', '').split(',') if b.strip()}
                buses.update(b for b in sim.get('responsibilities') or [] if b != '*')
                if buses:
                    self.peers[sim['instanceID']] = buses
                continue
            self.sim = sim
            for resID, resType in sim["resources"].items():
                if resType == "Network":
                    self.network = resID
            self.responsibility = sim['responsibilities']
            self.observers = sim['observers']
            self.parameters = sim['parameters']
        if self.sce["translators"]:
            print("We have translators")
            # translator topics are received by the main consumer (regex ...energy.Bus) and
            # buffered in the api, a second consumer would count every message twice
            self.other_instance_topics.append(self.topicPre + "Bus.translator.")

        print("fetching network", self.network, flush=True)
        self.resConsumer = KafkaConsumer(broker, registry, self.restopic, self.kid + ".res")
        while True:
            try:
                print("before polling")
                res = self.resConsumer.poll(1)
                print("polling: ", res)
                if (res is None):
                    continue
                resource = res.value()
                print("received resource! ", resource, flush=True)
                l = -1
                print(((resource['File'] is None) and (resource['FileReference'] is None)), resource['File'],
                      resource['FileReference'])
                if ((resource['File'] is None) and (resource['FileReference'] is None)):
                    continue
                if (resource['File'] is not None):
                    l = len(resource['File'])
                if ((resource['FileReference'] == self.network) and (
                        resource["Type"] == "Network")):  # would take sumo maps aswell
                    print("saving to disk", flush=True)
                    if (resource['File'] != None):
                        resBytes = resource['File']

                        newFile = open(baseDir + self.network, "wb")
                        for byte in resBytes:
                            newFile.write(byte.to_bytes(1, byteorder='big'))

                        newFile.close()

                    break
            except Exception as e:
                print("Unexpected error:", sys.exc_info()[0], flush=True)
                print("Unexpected error:", e, flush=True)
                time.sleep(1)
                print(".", end='', flush=True)
                
    def prepare(self):
        self.klog("started")

        #################################
        ####### 1. get more info ########
        self.wait_for_scenario()
        # fetching resources
        self.get_resources()

        ###############################
        ####### 2. start timing #######
        self.timeSync = TimeSync(broker, registry, self.timeTopic, self.kid + ".time",
                                 self.sce['execution']['syncedParticipants'], logging=False,
                                 timeoutHandler=self.handleTimeout)
        self.producer.on_sent = self.timeSync.notifiyAboutSentMessage

        for p in self.regexTopic:
            self.timeSync.addExpectedPattern(p)

        self.timeSync.joinTiming()
        self.producer.create_topics([self.topicPre+"bus"])

    def handleTimeout(self):
        # restarting the consumer would re-deliver uncommitted messages, the consumer
        # picks up new topics by itself (metadata refresh), so only report what is missing
        print("handleTimeout: still waiting for", self.timeSync.expectedReceiveCount,
              "received", self.timeSync.actualReceivedMsgCount, flush=True)

    def startMainConsumer(self):
        if (self.consumer is not None):
            self.consumer.stop()
            time.sleep(1)
            self.waitCounter += 1

        if (len(self.timeSync.inferedTopics) > 0):
            print("1 (re)subscribing to", self.timeSync.inferedTopics)
            self.consumer = KafkaConsumer(broker, registry, self.timeSync.inferedTopics, self.kid + "_consumer",
                                          cb=self.processMsg)
        else:
            print("2 (re)subscribing to", self.regexTopic)
            self.consumer = KafkaConsumer(broker, registry, self.regexTopic, self.kid + "_consumer", cb=self.processMsg)

        self.consumer.listenInBG()

    def processMsg(self, inMsg):
        # print("\n in processMsg\n")
        if inMsg != None:
            # print("== > > > received in ", inMsg.topic(), ", time =", inMsg.timestamp()[1], inMsg.value(), flush=True)
            # notify timesync about received msg
            timestamp = inMsg.timestamp()[1]  # 0 should be TIMESTAMP_CREATE_TIME
            topicBody = inMsg.topic()[len(self.topicPre):]
            topic = inMsg.topic()
            subject, tmp = topicBody.split(".", 1)
            # print("Subject: ", subject, flush=True)
            if subject == "Bus":
                bus = tmp.split(".", 1)[0]
                # special chars
                # edge = edge.replace("---2e", ".")
                realtopic = self.topicPre + subject + "." + bus
                # print(inMsg.topic(), "->", realtopic)
                # buffer before counting: once TimeSync sees the count, the data must be there
                if ".translator." in topic and self.api is not None:
                    self.api.on_translator_msg(inMsg)  # ← weiterleiten
                self.timeSync.notifiyAboutReceivedMessage(topic)
            else:
                self.timeSync.notifiyAboutReceivedMessage(topic)
                print(subject, "not supported jet")
                return

    def buses_to_observe(self):
        to_observe = []
        for observer in self.observers:
            if observer["task"] == "publish" and observer["element"] == "bus":
                for bus in observer["filter"].split(', '):
                    if bus not in to_observe:
                        to_observe.append(bus)
        return to_observe

    def run(self):
        print("\n\n_______________run_______________\n\n")
        try:

            self.klog("simulating")

            ### create api bridge and run  ######
            stepLengthMs = self.sim['stepLength']
            # mapFile = baseDir + self.roadMapFile
            network_file = self.network.split("///")[1]
            step_size = self.sim['stepLength']
            sim_end = self.sce['simulationEnd']
            # print("sim_end", sim_end, "step_size", step_size, "sim_end // step_size", sim_end // step_size)
            n_steps = max(1, sim_end // step_size)
            self.bbConsumer = KafkaConsumer(broker, registry, self.scetopic, self.kid + ".sce")
            save_scenario(self.scenarioID, self.sce)
            self.api = pandapowerAPI(network_file, self.timeSync, self.bbConsumer, self.producer, self.scenarioID, self.other_instance_topics,self.instanceID, step_size, n_steps, to_observe=self.buses_to_observe(), parameters=self.parameters, peers=self.peers)

            self.api.init(self.responsibility)
            self.startMainConsumer()

            iteration = 0
            while self.timeSync.currentLocalTime < sim_end:

                # 1. ask to proceed
                sssl = stepLengthMs
                self.timeSync.timeAdvance(sssl)


                try:
                    self.api.prepareStep(iteration)
                except Exception as e:
                    print("prepareStep catched exception ")
                    print(e)

                    # 3.2. Makefile the sim step simulate

                try:
                    # todo: compute all steps until next sssl at once
                    self.api.step(iteration)
                except Exception as e:
                    print("step catched exception ")
                    print(e)
                    raise
                # 4. process

                try:
                    self.api.processStep(iteration)
                except Exception as e:
                    print("processStep catched exception ")
                    print(e)

                try:
                    self.api.postStep(iteration, self.timeSync.currentLocalTime)
                except Exception as e:
                    print("postStep catched exception ")
                    print(e)
                    raise
                iteration = iteration + 1

            self.klog("finished")

        except Exception as e:
            print("main loop catched exception - vvvvvvvv")
            print(e)
            print("main loop catched exception - ^^^^^^^")
            self.klog("failed")
            raise

        finally:
            try:
                if self.api is not None:
                    self.api.write_results()
                    self.api.destroy()
            finally:
                if self.consumer is not None:
                    self.consumer.stop()
                if self.timeSync is not None:
                    self.timeSync.leaveTiming()
def main():
    if len(sys.argv) > 2:
        scenarioID, instanceID = sys.argv[1], sys.argv[2]
    else:
        print("Usage: python pandapowerWrapper_old.py <scenarioID> <instanceID>")
        sys.exit(1)

    try:
        wrapper = pandapowerWrapper(scenarioID ,instanceID)
        print("created Wrapper:", wrapper)

        wrapper.prepare()
        wrapper.run()

    except KeyboardInterrupt:
        print('\nCancelled by user. Bye!')


if __name__ == '__main__':
    main()
