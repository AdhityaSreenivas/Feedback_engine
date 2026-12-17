.PHONY: setup setup-core setup-muril test test-cov demo dashboard validate-data benchmark clean-demo

VENV_DIR ?= ../.venv
PYTHON := $(VENV_DIR)/bin/python
PYTEST := $(VENV_DIR)/bin/pytest
STREAMLIT := $(VENV_DIR)/bin/streamlit

# Optional overrides for validate-data against custom Round 2 datasets
FEEDBACK_FILE ?= outputs/demo/demo_feedback.parquet
STORE_MASTER ?= outputs/demo/demo_store_master.csv

setup:
	bash scripts/setup_dev.sh --dashboard

setup-core:
	bash scripts/setup_dev.sh --core

setup-muril:
	bash scripts/setup_dev.sh --dashboard --with-muril

test:
	$(PYTEST) -ra

test-cov:
	$(PYTEST) --cov=feedback_engine --cov-report=term-missing -ra

demo:
	$(PYTHON) scripts/generate_demo_data.py --output-dir outputs/demo --run-pipeline
	$(PYTHON) scripts/run_level1.py --mode dataset \
		--feedback-file outputs/demo/demo_feedback.parquet \
		--store-master outputs/demo/demo_store_master.csv \
		--model-artifact outputs/demo/demo_level1_model.joblib \
		--output-dir outputs/demo/pipeline_outputs

dashboard:
	$(STREAMLIT) run src/feedback_engine/dashboard/app.py

validate-data:
	@if [ "$(FEEDBACK_FILE)" = "outputs/demo/demo_feedback.parquet" ]; then \
		if [ ! -f "$(FEEDBACK_FILE)" ]; then \
			$(PYTHON) scripts/generate_demo_data.py --output-dir outputs/demo; \
		fi; \
		$(PYTHON) scripts/validate_round2_data.py \
			--feedback-file "$(FEEDBACK_FILE)" \
			--store-master "$(STORE_MASTER)" \
			--allow-synthetic \
			--audit-splits; \
	else \
		$(PYTHON) scripts/validate_round2_data.py \
			--feedback-file "$(FEEDBACK_FILE)" \
			--store-master "$(STORE_MASTER)" \
			--audit-splits; \
	fi

benchmark:
	HF_HUB_DISABLE_XET=1 $(PYTHON) scripts/benchmark_muril.py \
		--device cpu --n-records 64 --batch-sizes 1 4 8 16 --repeats 5 --max-length 160

clean-demo:
	rm -rf outputs/demo
