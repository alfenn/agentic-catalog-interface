FROM catalog-steward-b4/verifier:sha256-8a63d19f107c503e3425e6a69afd48aa69e32270226773594e4697079d826259
COPY key.json /private/key.json
COPY test.sh /tests/test.sh
RUN chmod 0700 /private && chmod 0755 /tests/test.sh
