# Product Requirements Document (PRD)

| Field | Value |
| --- | --- |
| **Project** | Prescriptive I/O Performance Analyzer |

---

## Objective

Build an automated, ML-driven diagnostic system that not only predicts disk I/O bottlenecks but prescribes specific algorithmic and database indexing solutions based on real-time telemetry.

## Design Philosophy

**"Never Settle."** The system must provide absolute clarity, high-performance telemetry processing, and a high-end, cinematic, and stark user experience that eliminates noise and focuses purely on actionable intelligence.

---

## 1. Operating System (OS) Module: Telemetry & Prediction

**Goal:** Capture low-level hardware performance and predict impending I/O failure states using machine learning.

### Detailed Workings

#### Data Ingestion Agent (Python/Bash)

- A lightweight daemon deployed on the host server.
- Interfaces directly with the Linux kernel using **eBPF** (Extended Berkeley Packet Filter) or standard utilities like `iostat` and `vmstat`.

**Key metrics collected:**

- `await` — average time for I/O requests to be served  
- `avgqu-sz` — average queue length of requests  
- `%util` — percentage of CPU time during which I/O requests were issued  
- Context switches and page faults  

#### Data Preprocessing Pipeline

- Raw metrics are collected at **1-second** intervals and aggregated into **1-minute** and **5-minute** rolling windows to smooth out micro-spikes.
- Data is normalized and pushed to an in-memory datastore (e.g., Redis) for immediate ML consumption.

#### The Predictive Engine (XGBoost + FastAPI)

- A pre-trained **XGBoost** classification model evaluates the live feature vector.
- **Output:** A **Risk Score** (0–100%) indicating the probability of an I/O bottleneck in the next 15 minutes.
- **Explainability:** If the Risk Score exceeds a threshold (e.g., 80%), the system generates **SHAP** (SHapley Additive exPlanations) values to isolate the specific OS metric driving the risk (e.g., "Risk is driven by a 400% spike in disk queue length").

---

## 2. Database Management System (DBMS) Module: Query Inspection

**Goal:** Correlate OS-level disk stress with the exact database transactions and queries executing at that moment.

### Detailed Workings

#### Database Connector

- A dedicated service that maintains a **read-only** connection to the target database (e.g., MySQL or PostgreSQL).

#### Active Polling (The Trigger)

1. When the OS Module flags a high Risk Score, it sends a **webhook** to the DBMS Module.
2. The DBMS module polls `performance_schema` (MySQL) or `pg_stat_activity` (PostgreSQL).

**Key metrics collected:**

- Long-running queries  
- Queries creating temporary tables on disk  
- Buffer pool miss rates  
- Lock wait times  

#### Execution Plan Extraction

- For the **top 3** most expensive queries currently running, the system automatically prepends `EXPLAIN FORMAT=JSON` to the query and executes it.
- This yields the database’s internal execution plan (e.g., full table scan, block nested loop, file sort).

---

## 3. Algorithm Design Module: The Prescriptive Engine

**Goal:** Act as an automated Database Administrator, crossing ML anomalies with DBMS execution plans to generate actionable code or architectural fixes.

### Detailed Workings

#### The Mapping Logic

Core rule-engine inputs:

1. Top SHAP values from the OS Module.  
2. JSON execution plan from the DBMS Module.  

#### Algorithmic Prescriptions (Core Scenarios)

**Scenario A: The $O(N)$ Scan Issue**

| Aspect | Detail |
| --- | --- |
| **Trigger** | SHAP highlights high sequential reads; DBMS EXPLAIN shows `type: ALL` (Full Table Scan). |
| **Prescription** | Parse the query’s `WHERE` clause. Generate DDL to create a **B-Tree Index** on filtered columns, reducing search time from $O(N)$ to $O(\log N)$. |

**Scenario B: Inefficient Sorting**

| Aspect | Detail |
| --- | --- |
| **Trigger** | SHAP highlights high temporary disk writes; DBMS EXPLAIN shows `Using filesort`. |
| **Prescription** | Identify the `ORDER BY` clause. Prescribe a **composite index** matching `WHERE` and `ORDER BY` to enable index-based sorting and avoid temporary sort tables on disk. |

**Scenario C: Algorithmic Thrashing (Pagination)**

| Aspect | Detail |
| --- | --- |
| **Trigger** | High random IOPS; query uses a large `OFFSET` (e.g., `LIMIT 100000, 50`). |
| **Prescription** | Detect offset-based pagination. Prescribe **Keyset (cursor-based) Pagination** at the application layer, using the last seen ID for an indexed seek instead of a sequential scan. |

---

## 4. Frontend Interface (Integration Layer)

**Goal:** Present insights and prescriptions in a clear, actionable format.

### Detailed Workings

| Area | Specification |
| --- | --- |
| **Tech stack** | Next.js, React, TypeScript |
| **Aesthetic & UX** | Brutalist, dark-mode design; stark typography; high-contrast alert states |

**Views:**

1. **Live Telemetry Canvas** — Real-time 3D or 2D visualization of disk queue length vs. active database connections.  
2. **The War Room (Alerts)** — Activates during bottlenecks; shows SHAP breakdown, offending query, and prescribed SQL fix side-by-side.  
