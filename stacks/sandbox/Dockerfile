# Aria Sandbox — isolated Python execution environment
FROM python:3.14-alpine

RUN apk add --no-cache git bash curl jq

COPY stacks/brain/locks/aria-sandbox.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt

WORKDIR /sandbox

COPY stacks/sandbox/server.py /sandbox/server.py
COPY stacks/sandbox/entrypoint.sh /sandbox/entrypoint.sh
RUN chmod +x /sandbox/entrypoint.sh

# S-101: Non-root user for security
RUN addgroup -S -g 1001 aria && \
    adduser -S -u 1001 -G aria aria && \
    chown -R aria:aria /sandbox

USER aria

EXPOSE 9999

ENTRYPOINT ["/sandbox/entrypoint.sh"]
