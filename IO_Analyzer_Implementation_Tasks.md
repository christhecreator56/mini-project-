# Implementation To-Do List: Prescriptive I/O Performance Analyzer

## Phase 1: OS Telemetry & Data Ingestion
- [ ] Set up the Python background daemon on a test Linux environment.
- [ ] Implement `eBPF` probes or `iostat` wrappers to capture `await`, `avgqu-sz`, and `%util`.
- [ ] Build the data preprocessing script to aggregate 1-minute and 5-minute rolling windows.
- [ ] Configure a lightweight local Redis instance for in-memory telemetry streaming.

## Phase 2: DBMS Integration & Query Capture
- [ ] Provision a test MySQL database with sample high-volume relational data to simulate load.
- [ ] Write the Python database connector to poll `information_schema.processlist`.
- [ ] Implement the automated trigger to run `EXPLAIN FORMAT=JSON` on queries taking longer than the defined threshold.
- [ ] Map the captured JSON execution plans to the corresponding OS telemetry timestamps.

## Phase 3: Machine Learning & Prescriptive Engine
- [ ] Train the baseline XGBoost classification model on a synthetic dataset of I/O spikes.
- [ ] Integrate the SHAP library to extract feature importance and isolate the specific OS metric bottleneck.
- [ ] Build the Python rule-engine matrix (Scenario A, B, C) to map SHAP values and JSON plans to SQL prescriptions.
- [ ] Implement the strict AI system guardrails into the inference layer to ensure only mathematically optimal algorithm/indexing solutions are generated.

## Phase 4: Frontend Architecture & UI/UX
- [ ] Initialize the Next.js project repository with TypeScript.
- [ ] Design the brutalist, high-contrast dark-mode UI components (War Room, Telemetry Canvas).
- [ ] Develop the live data ingestion logic on the frontend to plot queue lengths dynamically.
- [ ] Build the alert panel to display the SHAP breakdown, offending query, and SQL DDL prescription side-by-side.

## Phase 5: Version Control & Finalization
- [ ] Commit the initial architecture and modular backend to the `christhecreator56` GitHub repository.
- [ ] Write a comprehensive README detailing the system design, the prescriptive AI rules, and the methodology.
- [ ] Run a final end-to-end stress test (e.g., simulating a missing B-Tree index) to verify the system's prescriptive output.
