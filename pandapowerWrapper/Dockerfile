FROM python:3.12-slim
WORKDIR /app/pandapowerWrapper
COPY pandapowerWrapper/requirements-docker.txt .
RUN pip install --no-cache-dir --no-compile -r requirements-docker.txt
COPY PythonBaseWrapper/src /app/PythonBaseWrapper/src
COPY AvroSchemas /app/AvroSchemas
COPY pandapowerWrapper/*.py ./
COPY pandapowerWrapper/config.docker.properties config.properties
ENV PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1
ENTRYPOINT ["python", "-u", "pandapowerWrapper.py"]
