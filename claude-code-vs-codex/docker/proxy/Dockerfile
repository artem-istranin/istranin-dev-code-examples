# Egress proxy for code benchmarks: the agent container's only way out, allowing just the model APIs.
# The allowlist is mounted at /etc/tinyproxy/allow (one anchored host regex per line, from config.py).
FROM alpine:3.20
RUN apk add --no-cache tinyproxy
COPY tinyproxy.conf /etc/tinyproxy/tinyproxy.conf
EXPOSE 8888
CMD ["tinyproxy", "-d", "-c", "/etc/tinyproxy/tinyproxy.conf"]
