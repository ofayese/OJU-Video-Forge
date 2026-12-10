#!/bin/bash
# Emit "name|version" for every installed package, locale-independent order.
# Usage: narration_package_inventory.sh > inventory.txt
set -euo pipefail
dpkg-query -W -f='${Package} ${Version}
' | sed 's/ /|/' | LC_ALL=C sort
