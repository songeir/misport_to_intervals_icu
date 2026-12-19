FROM python:3.12-slim AS source
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates
RUN git init /src && cd /src && git fetch --depth=1 https://github.com/ShawnDiego/HealthMi.git 551ab4ef249dd1dc475161f9b4474e245c25b586 && git checkout FETCH_HEAD -- tools/mi-fitness-mcp-cn/src/mi_fitness_mcp

FROM python:3.12-slim
WORKDIR /app
RUN pip install --no-cache-dir httpx==0.28.1 'pydantic>=2,<3' platformdirs
COPY --from=source /src/tools/mi-fitness-mcp-cn/src/mi_fitness_mcp ./mi_fitness_mcp
COPY sync.py test_sync.py ./
RUN python -c "from mi_fitness_mcp.adapters.mi_fitness_cloud import MiFitnessCloudAdapter" && python -m unittest
ENTRYPOINT ["python","-u","sync.py"]
