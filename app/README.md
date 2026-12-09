# app: the Flower app of the hands-on

Derived from Flower's official `quickstart-pytorch` example at Flower 1.39.0 (tag
`framework-1.39.0`). Simple CNN, FedAvg, offline local data, IID or non-IID partitioning
set by configuration. The same app runs in deployed mode (main path) and in the
Simulation Engine (fallback); only the launch differs.

All commands below run from the **repository root**.

## Pinned versions

| Component | Version |
|---|---|
| Python | 3.12 (`app/.python-version`) |
| flwr[simulation] | 1.39.x (exact version via `uv.lock`) |
| ray | 2.55.1 (pinned by Flower) |
| flwr-datasets[vision] | 0.6.1 |
| torch / torchvision | 2.14.1 / 0.29.1, CPU |

## Install

From the repository root: the app is a member of the uv workspace defined in
`../pyproject.toml`, so the environment (`.venv/`) and the lock file (`uv.lock`) are at
the root, and every command below runs from there.

```bash
uv sync                    # app only
uv sync --group notebook   # + JupyterLab and matplotlib
```

## Prepare the data (once, with access to Zenodo and Hugging Face)

```bash
uv run python scripts/prepare_data.py                           # OrganAMNIST + Fashion-MNIST + CIFAR-10
uv run python scripts/prepare_data.py --dataset organamnist     # the hands-on dataset only
uv run python scripts/prepare_data.py --data-dir /path/to/shared # elsewhere than ~/.cache/fl-workshop
```

Each dataset becomes one file `<data-dir>/<name>.pt` (uint8 tensors): about 47 MB for
OrganAMNIST, 55 MB for Fashion-MNIST and 185 MB for CIFAR-10. OrganAMNIST comes from
Zenodo (MedMNIST v2, checked by MD5); its official train and validation splits are merged
into the training set. After that, nothing goes online: the app forces `HF_HUB_OFFLINE=1`. For a hub or a training room, prepare the files once and copy
the folder to each machine (or share it read-only).

## Run a simulation (fallback path)

Linux / macOS:

```bash
# 1. Do not reinstall the dependencies at every run (see below)
export FLWR_DISABLE_RUNTIME_DEPENDENCY_INSTALLATION=1

# 2. Number of simulated clients and Ray CPU cap (once)
#    Without a cap, Ray takes every core of the machine.
uv run flwr federation simulation-config @none/default local \
  --num-supernodes 5 --client-resources-num-cpus 1 --init-args-num-cpus 5

# 3. Run
uv run flwr run app --stream
uv run flwr run app --stream --run-config "partitioning='dirichlet' dirichlet-alpha=0.1"
```

Windows PowerShell:

```powershell
$env:FLWR_DISABLE_RUNTIME_DEPENDENCY_INSTALLATION = "1"
uv run flwr federation simulation-config "@none/default" local `
  --num-supernodes 5 --client-resources-num-cpus 1 --init-args-num-cpus 5
uv run flwr run app --stream --run-config "partitioning='dirichlet' dirichlet-alpha=0.1"
```

String values in `--run-config` take single quotes. Exercises change only the run
config, never the code.

## Room federation (deployed mode, phase 2)

One SuperLink for the room (trainers), one SuperNode per participant. Each SuperNode
sets its seat and its local epochs in its node config; the run sets the number of
partitions and the round deadline. Hub setup and the trainers' commands:
[`infra/README.md`](../infra/README.md).

```bash
# Trainers: SuperLink (Fleet API on 0.0.0.0:9092, HTTP API on 127.0.0.1:9093)
uv run flower-superlink --insecure --disable-runtime-dependency-installation --port 9093
# Each participant (what notebooks/join.ipynb runs through flworkshop.room.join)
uv run flower-supernode --insecure --superlink 127.0.0.1:9092 --port 9107 --node-config "seat=7 local-epochs=2 city='Lyon'"
# Trainers: the run, on the `room` connection of ~/.flwr/config.toml
uv run flwr run app room --stream --run-config "run-name='room' partitioning='pathological' num-partitions=25 sim-deadline=1.5 round-timeout=30 num-server-rounds=30 fraction-evaluate=0.0"
```

The room run uses the simulated deadline (`sim-deadline`, as in step 3): a SuperNode
whose simulated training time is over it answers "late" and is left out. Each round,
the server also stops waiting after `round-timeout` seconds
(`strategy.start(timeout=...)`): a SuperNode that has not answered is "late" too; a
reply that arrives later is still pulled, only to record the delay. The ServerApp also
measures each on-time client's impact (leave-one-out: accuracy of the average with and
without its update, on a 2,000-image test subset) and writes a leaderboard into the
run's results; the dashboard shows it in the **Room** tab.

### Room map

The dashboard's **Map** tab shows where the seats connect from, on a map of Europe. The
place is **declared**, never guessed from the network: an IP address says nothing
useful on a hub (every SuperNode connects from the VM itself), VPNs and institutional
gateways move it, Flower does not pass it to the ServerApp, and it is personal data
(GDPR).

- `city` in the node config is optional: a town or a country (`'Orsay'`, `'Lyon'`,
  `'München'`, `'Allemagne'`, `'Brest, France'`). Large cities and countries are also
  known by their names in other languages.
  `room.join(city=...)` checks it at once and prints the place it found.
- The ClientApp resolves it on the participant's machine against
  `flworkshop/places_data.py`: about 9,200 places (in Europe, every town of 15,000
  inhabitants and more, plus Saclay, Bruyères-le-Châtel, Bures-sur-Yvette and Sophia
  Antipolis; elsewhere, capitals and cities of a million) and every country
  and sends only the place id (`lyon-fr`) in the `info` record of its replies. Unknown
  text: no place, and a warning in the SuperNode log.
- The ServerApp keeps the places in the run's results (`places`, and `place` per
  leaderboard row); `server-city` in the run config draws the room server too.
- The basemap (`dashboard/europe-map.js`) and the places list are generated once by
  `scripts/make_room_map.py`; nothing is downloaded during the workshop. Places:
  [GeoNames](https://www.geonames.org) (CC BY 4.0); countries and land: Natural Earth
  (public domain).
- On the map, places whose circles would overlap (Paris, Orsay, Saclay...) share one
  circle, labelled with the largest place and the number of others (`Paris +3`); the
  table and the tooltip list them one by one.

## Configuration (`[tool.flwr.app.config]`, overridable with `--run-config`)

| Key | Default | Role |
|---|---|---|
| `num-server-rounds` | 10 | Number of federated rounds |
| `local-epochs` | 2 | Local epochs per round |
| `learning-rate` | 0.01 | Client SGD learning rate (0.1 diverges) |
| `batch-size` | 32 | Batch size |
| `fraction-train` | 1.0 | Share of clients sampled for training in each round |
| `fraction-evaluate` | 1.0 | Share of clients asked to evaluate |
| `dropout-rate` | 0.0 | Probability that a sampled client "disconnects" during a round |
| `proximal-mu` | 0.0 | > 0 enables the FedProx proximal term |
| `dataset` | `organamnist` | `organamnist`, `fashion_mnist` or `cifar10` |
| `partitioning` | `iid` | `iid`, `dirichlet`, `specialists` (OrganAMNIST only) or `pathological` |
| `dirichlet-alpha` | 0.1 | Smaller = more unbalanced (0.1: very non-IID) |
| `classes-per-partition` | 2 | Classes per client with `pathological` (drawn at random) |
| `num-partitions` | 0 | Number of parts the data is split into; 0 = one per simulated client. Room federation: the seats handed out |
| `round-timeout` | 0.0 | Round deadline in seconds (deployed mode); later updates are left out; 0 = Flower's default (3,600 s) |
| `sim-deadline` | 0.0 | Simulated round deadline in seconds: each client "trains" 5,000 images per second; a client over it answers late without training; 0 = none |
| `seed` | 42 | Seed of the partitioning, the initial model and training (reproducible runs) |
| `data-dir` | `""` | Folder of the `.pt` files; empty = `~/.cache/fl-workshop` |
| `run-name` | `""` | Name of the run in the dashboard (results file `<runs dir>/<run-name>.json`); empty = `run-<run id>` |
| `results-file` | `""` | Absolute path of the results JSON, overrides `run-name` (used by `scripts/calibrate.py`) |
| `server-city` | `""` | Room map: where the room server is, a city or a country (`'Montpellier'`); empty = not drawn |

## See what each client receives

```bash
uv run python scripts/show_partitions.py
uv run python scripts/show_partitions.py --partitioning dirichlet --alpha 0.1
uv run python scripts/show_partitions.py --partitioning specialists
uv run python scripts/show_partitions.py --partitioning pathological --classes-per-partition 2
```

The script uses the same code as the app: the table is exactly the class split between
the simulated clients.

`specialists` is a fixed split, defined for OrganAMNIST in `flworkshop/data.py`
(`SPECIALISTS`): client *i* is a hospital department and holds every image of its organs.

| Client | Department | Organs |
|:---:|---|---|
| 0 | Cardiology | heart |
| 1 | Nephrology | kidney-left, kidney-right |
| 2 | Pulmonology | lung-left, lung-right |
| 3 | Orthopaedics | femur-left, femur-right |
| 4 | Hepato-gastro | liver, pancreas |
| 5 | Urology | bladder |

With more clients, the list starts again and the copies of a department share its
images. With 5 clients, the bladder and the spleen belong to no department, on
purpose: nobody can learn them (the spleen never has a department). The dashboard shows
the department next to each client number.

## Calibration

`scripts/calibrate.py` chains simulations, stores results in
`results/calibration/<phase>/` (one JSON and one log per run) and produces a table
(`summary.csv`) and curves (`curves.png`). Finished runs are skipped: you can interrupt
and restart. The committed results are in `references/calibration/`.

```bash
uv run python scripts/calibrate.py --phase hparams        # lr x local epochs, IID, 10 rounds
uv run python scripts/calibrate.py --phase noniid         # IID, Dirichlet 1.0 / 0.3 / 0.1, pathological
uv run python scripts/calibrate.py --phase fedprox        # Dirichlet 0.1 with mu = 0, 0.01, 0.1, 1
uv run python scripts/calibrate.py --phase participation  # fraction-train and dropout-rate, Dirichlet 0.1
uv run python scripts/calibrate.py --phase commcomp       # rounds x local epochs at equal budget, IID and Dirichlet 0.1
uv run python scripts/calibrate.py --phase noniid --report-only   # print again without running
```

The `noniid` and `fedprox` phases reuse the best (lr, epochs) pair of the `hparams` phase
that fits the budget (`--budget`, 30 s per round by default). `--cpus` (5 by default)
sets the CPUs given to Ray: match what a participant will have, so the measured times
are representative.

Table columns: `acc_r1` / `acc_r5` / `acc_final` (global test accuracy after round 1, 5
and the last one), `sec_per_round` (median, first round excluded), `warmup_s` (first
round, which includes Ray start-up and data loading), `total_s` (total run time).

On a shared compute node, run the calibration inside an allocation rather than on a
login node, for example `srun -c 8 --time 02:00:00 uv run python scripts/calibrate.py ...`.

## Pitfalls (Flower 1.39)

- **`flwr new` is no longer offline.** The command downloads apps from Flower Hub
  (`api.flower.ai`). This project was taken from Flower's GitHub repository instead.
- **Dependency reinstall at every run.** By default, each `flwr run` recreates an
  environment under `~/.flwr/runtime-envs/` and reinstalls all dependencies of
  `pyproject.toml` with `uv sync`. Offline, or without the uv cache, this fails or
  downloads several GB. `FLWR_DISABLE_RUNTIME_DEPENDENCY_INSTALLATION=1` runs the app
  directly in the project's `.venv`. The variable must be set when the local SuperLink
  starts (at the first `flwr run`, in the background): it then keeps the environment it
  started with. If the log shows `uv sync took ...`, stop the SuperLink
  (`pkill -u $USER -f flower-superlink`), export the variable, run again.
- **`flwr` must be declared with `>=`.** Flower refuses `==` on its own dependency
  (`fab-format-version = 1`). The exact version is guaranteed by `uv.lock`.
- **Number of simulated clients.** It is no longer set in `pyproject.toml` but on the
  local SuperLink (command above).
- **Local SuperLink ports on a shared machine.** The local simulation SuperLink
  listens on fixed ports (39091, 39093): a second user's `flwr run` would run inside
  the first user's SuperLink. `viz.setup()` sets `FLWR_LOCAL_SUPERLINK_HTTP_API_PORT`
  and `FLWR_LOCAL_CONTROL_API_PORT` per user (see `infra/README.md`).
- **One ClientApp process per message in deployed mode.** Each round, every SuperNode
  starts a fresh `flwr-clientapp` process (imports, data loading): about 5 s before
  training starts. A wall-clock deadline (`round-timeout`) under 20 s marks everyone
  late; the room run therefore uses `sim-deadline`, with `round-timeout` as a safety net.
- **Data path.** The app runs from an installed copy in `~/.flwr/apps/`, not from this
  folder: a relative path such as `data/` would not work. Hence an absolute default
  folder (`~/.cache/fl-workshop`).

## Structure

```
app/
├── flworkshop/
│   ├── client_app.py        # ClientApp: training and evaluation on local data
│   ├── server_app.py        # ServerApp: FedAvg, global evaluation, per-client and per-message tracking
│   ├── data.py              # Offline loading and partitioning (flwr-datasets)
│   ├── task.py              # Model, train (optional FedProx) and test
│   ├── baselines.py         # "Solo" and "centralised" references
│   ├── dashboard_server.py  # Local HTTP server of the dashboard (files + JSON API)
│   ├── paths.py             # Where dashboard/, references/ and results/ live
│   ├── room.py              # Phase 2: start / check / stop the participant's SuperNode
│   └── viz.py               # Notebook setup (federation, per-user ports, data check) and dashboard link
└── pyproject.toml           # Dependencies, app configuration, CPU PyTorch index
```

The uv workspace (`pyproject.toml` with the notebook dependency group and the supported
platforms, `uv.lock`, `.python-version`, `.venv/`) is at the repository root.

`paths.py` locates the repository root as the parent of `app/`; set `FL_WORKSHOP_ROOT`
to use another root.

## "Solo" and "centralised" references

To show what FL brings, each federated run is compared with two references computed
with exactly the same data, initial model, seeds and budget (rounds x local epochs):

- **solo**: each client trains its own model on its own data, exchanging nothing (a
  one-client federated run, without averaging);
- **centralised**: one model trained on the union of the clients' data, the upper bound
  that FL tries to approach without gathering the data.

They are **precomputed once** and shipped in `references/`: participants do not
recompute them. It takes a few CPU minutes per configuration:

```bash
uv run python scripts/compute_baselines.py                 # OrganAMNIST: specialists, Dirichlet 0.1, IID
uv run python scripts/compute_baselines.py --dataset all   # + Fashion-MNIST and CIFAR-10 (pathological)
sbatch scripts/compute_baselines.slurm                                   # on Adastra (replace <project>)
```

A reference is used only if its configuration matches the run exactly (dataset,
partitioning, rounds, epochs, learning rate, batch, seed, number of clients). After a
change of the defaults in `pyproject.toml`, recompute it (`--force`).

## Notebook and dashboard

```bash
uv sync --group notebook
uv run jupyter lab notebooks/simulation.ipynb
```

The notebook launches every run with Flower's own command,
`!flwr run app --stream --run-config "..."`, as in a terminal. The ServerApp writes one
results JSON per run to the runs folder (`~/.cache/fl-workshop/runs`, or
`FL_WORKSHOP_RUNS`), and a **web dashboard**, opened in a tab next to the notebook,
lists that folder and follows the latest run, round by round. `viz.setup()` starts its
server (on `127.0.0.1:8050`, or the next free port) and prints the link.

| Tab | Content |
|---|---|
| Solo or together? | Federated model versus the "solo" and "centralised" references: curves, classes recognised by each model, each client's data |
| The run | Local models in each round, participation (sampled, disconnected), drift, per-class accuracy |
| Network | One round replayed as an animation: server ↔ client messages, real timeline, volumes exchanged versus data kept |
| Compare | Several runs overlaid and a summary table |

| Function | Role |
|---|---|
| `viz.setup(num_clients=5, cpus=2)` | Environment variables, simulated federation, data check, dashboard start; restarts a local SuperLink started without the right variables; moves to the repository root and puts this environment's `flwr` first on the PATH, so `!flwr run app ...` works |
| `viz.dashboard(name=None, view="together")` | Link to the dashboard, on a run and a tab (`together`, `run`, `network`, `compare`); without a name, it follows the latest run |

Other Flower commands work the same way from the notebook: `!flwr ls` (runs known to
the SuperLink), `!flwr log <run id> --show`, `!flwr stop <run id>`. `setup()` also sets
`OMP_NUM_THREADS=1`: one thread per process, to share the machine.

**Runs folder on a shared machine.** The ServerApp runs under the account that started
the SuperLink. To let several users read the same results (one SuperLink for a group or
a room), set `FL_WORKSHOP_RUNS` to a shared folder both where the SuperLink starts and
in the notebooks that open the dashboard.

**Dashboard access.** The server only listens on the local machine:
- notebook on your own computer: the `http://localhost:8050/` link opens directly;
- JupyterHub: the link goes through `jupyter-server-proxy` (`…/user/<name>/proxy/8050/`),
  to install on the hub;
- Google Colab: `viz.dashboard()` goes through Colab's proxy;
- remote JupyterLab over an SSH tunnel: add `-L 8050:localhost:8050` to the tunnel.

**What the Network tab shows.** The server receives a round's replies as one batch; the
timeline is rebuilt after each round from the message timestamps (`created_at`), then
replayed faster (3.5 to 7 s). In deployed mode, these timestamps come from the client
machines' clocks: they must be synchronised (NTP).

**Where the per-client data come from.** Each client attaches to its replies its
partition id, training time and host name (a `ConfigRecord`, which FedAvg does not
aggregate); the server evaluates each received local model on 2,000 test images before
aggregation and records the size and timestamp of each message. Aggregation itself is
unchanged, and everything works the same way in deployed mode.
