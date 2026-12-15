ARG MAVEN_IMAGE=maven:3.9-eclipse-temurin-11
FROM ${MAVEN_IMAGE} AS builder
WORKDIR /build
# Resolve ordinary dependencies from Central before trying the Confluent repository.
RUN mkdir -p /root/.m2 && printf '%s\n' \
    '<settings><profiles><profile><id>central-first</id><repositories>' \
    '<repository><id>central</id><url>https://repo.maven.apache.org/maven2</url></repository>' \
    '</repositories></profile></profiles><activeProfiles><activeProfile>central-first</activeProfile></activeProfiles></settings>' \
    > /root/.m2/settings.xml
COPY JavaBaseWrapper/ JavaBaseWrapper/
RUN mvn -B -ntp -Dmaven.test.skip=true -Dassembly.skipAssembly=true -f JavaBaseWrapper/pom.xml install
COPY SimService/ SimService/
RUN mvn -B -ntp -Dmaven.test.skip=true -f SimService/pom.xml package

FROM eclipse-temurin:11-jre-jammy
WORKDIR /app
COPY --from=builder /build/SimService/target/SimService-*-jar-with-dependencies.jar SimService.jar
COPY --from=builder /build/SimService/target/SendScenarioObject.jar .
COPY SimService/config.docker.properties config.properties
ENTRYPOINT ["java", "-jar", "/app/SimService.jar"]
