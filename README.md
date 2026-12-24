# VIPER — Visual Image Processing Pipeline Engine & Routing

**Senior Project | Computer Engineering, Chitralada Technology Institute**

VIPER is a web platform for learning image processing. Learners connect nodes into a workflow and run
real algorithms on real images instead of writing a script line by line. Teachers turn a workflow into a
graded exercise, and the system runs each submission and scores it against the teacher's answer.

![Lab with a homography workflow](.github/images/lab.png)

The web app is in Thai, with the main menu in English. The screenshots use sample data.

## What it does

**Learners**
- Read lessons, build a workflow in the Lab, and submit it for automatic grading.
- See the score with a reason for each criterion, open hints, and submit again. The best score counts.

**Teachers**
- Create courses and lessons with rich text and attached files.
- Build a lesson Lab from an answer workflow, and choose which nodes are hidden, locked or editable.
- Set hints, grading criteria and weights. Review submissions, override a score, or grade again.

**Administrators**
- Manage users, teaching rights and bans, and delete accounts.
- Read the platform logs, restore or purge items in the Bin, and change system limits.

**Everyone**
- Use the free Lab and the Official and Public templates, and save private templates.
- Visitors can browse the home page, courses and templates without signing in.

| Lesson Lab with a graded submission | Course editor |
| :---: | :---: |
| ![Lesson Lab](.github/images/lesson-lab.png) | ![Course editor](.github/images/course-editor.png) |

## Nodes

| Group | Nodes |
| :--- | :--- |
| Input | Image Input, Multi Image Input, Model Input |
| Feature Extraction | SIFT, SURF, ORB |
| Matching | BFMatcher, FLANN Matcher |
| Object Alignment | Homography Align, Affine Align |
| Classification | Otsu's Threshold, Snake (Active Contour) |
| Object Detection & XAI | YOLO Dataset Builder, YOLO Train, YOLO Detect / Test, YOLO Grad-CAM |
| Evaluation | Classification Evaluation, Detection Evaluation |
| Quality Assessment | BRISQUE, PSNR, SSIM |
| Frequency Domain | Fourier Spectrum, Frequency Filter, Notch Filter, Fourier Combine, Gaussian Convolution |
| Saver | Save Image, Save JSON |

The Enhancement, Restoration and Segmentation groups are in the code but turned off.

SURF needs an OpenCV build with the non-free modules. The [Dockerfile](Dockerfile) builds one; the
OpenCV that `pip` installs does not include it.

### YOLO workflow

1. **Multi Image Input** takes the training images.
2. **YOLO Dataset Builder** is where you name the classes and draw the boxes. By default it keeps 20% of the
   images for validation.
3. **YOLO Train** trains from `models/yolo11n.pt` and outputs its `best.pt`.
4. **YOLO Detect / Test** and **YOLO Grad-CAM** use the connected model, or `models/yolo11n.pt` when none is
   connected.
5. **Detection Evaluation** reports precision, detection rate `TP / (TP + FN)`, false detection rate
   `FP / (TP + FP)` and the TP / FP / FN counts on the validation images.

The Official template **Shapes — End-to-End Training & Evaluation** runs all of these steps on bundled data.

[`tests/compare_yolo`](tests/compare_yolo/README.md) trains and explains a model without VIPER's code, to
compare the results with VIPER's.

## How grading works

1. The teacher's answer workflow is run once and its results are stored.
2. A submission joins a queue. A separate process runs the learner's workflow on the server.
3. Each criterion compares the learner's result with the answer: IoU for masks, corner distance for
   alignment, PSNR for images, a tolerance for numbers, and the structure of the workflow.
4. The weighted criteria give a score out of 10.

## Architecture

```mermaid
flowchart LR
    Web["Web app<br/>React + React Flow"] <--> API
    subgraph API["FastAPI"]
        Core["Accounts, courses, templates"]
        Nodes["Node runner<br/>OpenCV, YOLO"]
        Queue["Grading queue<br/>separate processes"]
    end
    API <--> DB[("PostgreSQL")]
    API <--> Files[("File storage<br/>images, models")]
```

| Layer | Technology |
| :--- | :--- |
| Frontend | React 19, TypeScript, Vite, React Router, React Flow, Tiptap |
| Backend | Python 3.11, FastAPI, SQLAlchemy |
| Database | PostgreSQL 15 |
| Image processing | OpenCV, scikit-image, SciPy |
| Detection and XAI | Ultralytics YOLO, PyTorch, Grad-CAM |
| Sign-in | Google OpenID Connect, or account names for a site opened by IP address |
| Testing | Pytest, Node test runner, Playwright |
| Production | Docker Compose, Caddy |

## Run it locally

You need Python 3.11, Node.js 20.19+ or 22.12+, and Docker.

**1. Settings**

```bash
cp .env.example .env
```

Edit `.env`:
- Set `SESSION_SECRET` to a long random string, for example from `openssl rand -hex 32`.
- To sign in with Google, set `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET`, and put your address in
  `VIPER_ADMIN_EMAILS` to become an administrator.
- To sign in without Google, add `VIPER_NAME_LOGIN=true`. People then enter with an account name and no
  password, so use it only on a trusted network.

**2. Database**

```bash
docker compose up -d postgres_db
```

**3. Backend**

```bash
python3.11 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m uvicorn server.main:app --reload --host 127.0.0.1 --port 8000
```

The tables and the Official templates are created on the first start. The API docs are at
<http://127.0.0.1:8000/docs>.

**4. Web app**, in another terminal

```bash
cd my-react-flow-app
npm ci
npm run dev
```

Open <http://localhost:5173>.

With `VIPER_NAME_LOGIN=true`, create the administrator account after the backend has started once:

```bash
.venv/bin/python -m server.set_password admin
```

## Tests

```bash
.venv/bin/python -m pytest   # backend
scripts/check.sh             # backend, lint, build and frontend tests against the baseline
```

`scripts/check.sh` ends with `CHECK PASS` or `CHECK FAIL`. The SURF tests fail without the non-free OpenCV
build; the baseline allows for them.

## Deployment

The [`deploy`](https://github.com/HungryBro/VIPER/tree/deploy) branch holds the production setup: PostgreSQL,
the backend and Caddy in Docker Compose. The steps are in
[docs/deploy.md](https://github.com/HungryBro/VIPER/blob/deploy/docs/deploy.md) (Thai). VIPER runs on a VM at
the institute and opens only from the campus network.

## Project structure

```text
VIPER/
├── my-react-flow-app/   # web app: Lab editor (src/) and platform pages (src/platform/)
├── server/              # FastAPI backend: routers/, algos/, grading and queues
├── models/              # bundled YOLO weights
├── tests/               # backend tests
├── scripts/             # checks, backup and restore
├── outputs/samples/     # sample images for the Official templates
├── Dockerfile           # backend image with the non-free OpenCV
└── docker-compose.yml   # PostgreSQL and Adminer for development
```
