#!/bin/sh
mkdir -p /logs/verifier
exec python -m catalog_steward.harbor.verify
