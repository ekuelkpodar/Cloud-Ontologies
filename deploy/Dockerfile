# IMPLEMENTED BUT UNVERIFIED: never built in the authoring workspace (no container runtime there).
FROM python:3.13-slim
WORKDIR /app
COPY pyproject.toml requirements.lock README.md ./
COPY packages ./packages
COPY ontology ./ontology
COPY fixtures ./fixtures
COPY policies ./policies
RUN pip install --no-cache-dir -r requirements.lock && pip install --no-cache-dir --no-deps .
RUN useradd --system --uid 10001 aci && mkdir /data && chown aci /data
USER aci
ENV ACI_AUTH=demo
EXPOSE 8000
# Inside the container the listener must be non-loopback; compose publishes it on the host's loopback only.
CMD ["aci", "serve", "--data-dir", "/data", "--host", "0.0.0.0", "--port", "8000", "--allow-non-loopback"]
