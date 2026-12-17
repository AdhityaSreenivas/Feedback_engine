#!/usr/bin/env bash
set -euo pipefail

# Non-destructive reproducible developer setup script for Feedback Engine.
# Never deletes an existing virtual environment or modifies user config/data files.

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
# The virtual environment lives at the git root, one level above FULL_CODE/.
VENV_DIR="${VENV_DIR:-${REPO_ROOT}/../.venv}"

INSTALL_DASHBOARD=1
INSTALL_MURIL=0

for arg in "$@"; do
  case "${arg}" in
    --core)
      INSTALL_DASHBOARD=0
      ;;
    --dashboard)
      INSTALL_DASHBOARD=1
      ;;
    --with-muril)
      INSTALL_MURIL=1
      ;;
    -h|--help)
      echo "Usage: $0 [--core] [--dashboard] [--with-muril]"
      echo "  --core        Install core Level 1 pipeline + pytest dev tools only."
      echo "  --dashboard   Install core + dev + Streamlit dashboard (default)."
      echo "  --with-muril  Additionally install optional PyTorch + Transformers MuRIL dependencies."
      exit 0
      ;;
    *)
      echo "Unknown option: ${arg}" >&2
      exit 2
      ;;
  esac
done

PYTHON_BIN="${PYTHON_BIN:-}"
if [ -z "${PYTHON_BIN}" ]; then
  if command -v python3.11 >/dev/null 2>&1; then
    PYTHON_BIN="python3.11"
  elif command -v python3 >/dev/null 2>&1; then
    PYTHON_BIN="python3"
  else
    echo "Error: Python >= 3.11 is required but was not found on PATH." >&2
    exit 1
  fi
fi

"${PYTHON_BIN}" -c 'import sys; assert sys.version_info >= (3, 11), f"Python >=3.11 required, found {sys.version}"'

if [ ! -d "${VENV_DIR}" ]; then
  echo "Creating virtual environment at ${VENV_DIR} using ${PYTHON_BIN}..."
  "${PYTHON_BIN}" -m venv "${VENV_DIR}"
else
  echo "Reusing existing virtual environment at ${VENV_DIR} (non-destructive)."
fi

"${VENV_DIR}/bin/python" -m pip install --upgrade pip

if [ "${INSTALL_DASHBOARD}" -eq 1 ]; then
  echo "Installing core package, dev tests, and Streamlit dashboard..."
  "${VENV_DIR}/bin/pip" install --upgrade-strategy only-if-needed -e "${REPO_ROOT}[dev,dashboard]"
else
  echo "Installing core Level 1 package and dev tests (without Streamlit or PyTorch)..."
  "${VENV_DIR}/bin/pip" install --upgrade-strategy only-if-needed -e "${REPO_ROOT}[dev]"
fi

if [ "${INSTALL_MURIL}" -eq 1 ]; then
  echo "Installing optional MuRIL runtime ([muril]: torch + transformers)..."
  "${VENV_DIR}/bin/pip" install --upgrade-strategy only-if-needed -e "${REPO_ROOT}[muril]"
fi

echo "Setup complete. Python environment: ${VENV_DIR}"
