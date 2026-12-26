#!/bin/bash
export PYTHONPATH=/opt/shonga-health:/opt/shonga-health/vendor
exec /usr/bin/python3 /opt/shonga-health/shonga_health/app.py "$@"
