#!/usr/bin/env sh
# Rebuild the Vault interface (web/src/*.ts -> web/dist/app.js). Only needed after editing the TypeScript.
# A pre-built web/dist/app.js ships with the project, so normal users never need Node.js.
set -e
cd "$(dirname "$0")/../web"
npx --yes esbuild@0.25 src/main.ts --bundle --format=iife --target=es2020 --outfile=dist/app.js
