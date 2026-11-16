// Rebuild the scratch database and seed the synthetic organization BEFORE the servers start.
import { execSync } from "node:child_process";
import { rmSync } from "node:fs";

rmSync("../backend/.e2e-storage", { recursive: true, force: true });
execSync("uv run python -m scripts.e2e_reset", {
  cwd: "../backend",
  stdio: "inherit",
  env: {
    ...process.env,
    DATABASE_URL: "postgresql+psycopg://atlas:atlas@localhost:5433/atlas_test",
    STORAGE_PATH: "./.e2e-storage",
    LLM_PROVIDER: "extractive",
  },
});
