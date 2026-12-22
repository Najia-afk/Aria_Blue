# Aria's sandbox: an isolated computer where she tries things out
FROM python:3.14-slim

RUN apt-get update && apt-get install -y --no-install-recommends git bash curl jq && rm -rf /var/lib/apt/lists/*

COPY stacks/brain/locks/aria-sandbox.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt

WORKDIR /sandbox

COPY stacks/sandbox/server.py /sandbox/server.py
COPY stacks/sandbox/entrypoint.sh /sandbox/entrypoint.sh
RUN chmod +x /sandbox/entrypoint.sh

# S-101: Non-root user for security. /workspace is hers: a volume that takes this owner on its first start.
RUN groupadd -r -g 1001 aria && \
    useradd -r -u 1001 -g aria -d /workspace aria && \
    mkdir -p /workspace && chown -R aria:aria /sandbox /workspace

USER aria

EXPOSE 9999

ENTRYPOINT ["/sandbox/entrypoint.sh"]
