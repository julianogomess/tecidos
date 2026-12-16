import truststore

# Use the operating system's certificate store instead of certifi's bundle, so HTTPS
# works behind antivirus/proxies that inspect TLS (otherwise LangSmith tracing and
# Studio fail with CERTIFICATE_VERIFY_FAILED). Runs before any HTTP client is created.
truststore.inject_into_ssl()
