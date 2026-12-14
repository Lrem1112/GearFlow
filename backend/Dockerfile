FROM maven:3.9-eclipse-temurin-21 AS build
WORKDIR /src
COPY pom.xml .
COPY src src
RUN --mount=type=cache,target=/root/.m2 mvn -B -ntp package
FROM eclipse-temurin:21-jre
WORKDIR /app
COPY --from=build /src/target/gearflow-*.jar app.jar
RUN mkdir /app/private-evidence && chown 10001 /app/private-evidence
USER 10001
EXPOSE 8080
ENTRYPOINT ["java","-jar","app.jar"]
