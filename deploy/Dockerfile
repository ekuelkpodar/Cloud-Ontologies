# syntax=docker/dockerfile:1
# VERIFIED LOCALLY 2026-12-21: built and run through deploy/compose.yaml. NOT verified: any registry push, any
# orchestrator other than Compose, any platform other than linux/amd64.
FROM python:3.13-slim
WORKDIR /app
COPY pyproject.toml requirements.lock README.md ./
COPY packages ./packages
COPY ontology ./ontology
COPY fixtures ./fixtures
COPY policies ./policies
# Optional build secret `ca_bundle`: a CA bundle for networks whose egress proxy re-signs TLS. It is mounted for this
# step only and is not copied into the image. Without it pip uses its default trust store.
RUN --mount=type=secret,id=ca_bundle,required=false \
    if [ -s /run/secrets/ca_bundle ]; then export PIP_CERT=/run/secrets/ca_bundle; fi; \
    pip install --no-cache-dir -r requirements.lock && pip install --no-cache-dir --no-deps .
RUN useradd --system --uid 10001 aci && mkdir /data && chown aci /data
USER aci
ENV ACI_AUTH=demo
EXPOSE 8000
# Inside the container the listener must be non-loopback; compose publishes it on the host's loopback only.
CMD ["aci", "serve", "--data-dir", "/data", "--host", "0.0.0.0", "--port", "8000", "--allow-non-loopback", "--demo-identities-in-container"]
