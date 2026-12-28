FROM apache/airflow:2.10.5-python3.12

WORKDIR /opt/airflow/app

COPY --chown=airflow:root pyproject.toml README.md ./
COPY --chown=airflow:root src ./src

RUN pip install --no-cache-dir .
