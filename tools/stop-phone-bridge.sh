#!/usr/bin/env bash
pkill -f "tools/phone_bridge.py" && echo "Phone bridge stopped." || echo "Phone bridge was not running."
