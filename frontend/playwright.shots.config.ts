import { defineConfig } from "@playwright/test";
import base from "./playwright.config";

// Captures the screenshots used in the README/case study. Not part of the test suite.
export default defineConfig({ ...base, testMatch: ["**/*.capture.ts"], reporter: "list", timeout: 240_000 });
