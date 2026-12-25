PYTHON ?= python3
PYTHONPATH_SRC = PYTHONPATH=src

.PHONY: test verify-bench preflight eval-mock

test:
	$(PYTHONPATH_SRC) $(PYTHON) -m unittest discover -s tests -v

verify-bench:
	$(PYTHONPATH_SRC) $(PYTHON) -m env_auditor verify-bench
	$(PYTHONPATH_SRC) $(PYTHON) -m env_auditor verify-bench --manifest benchmark/manifest-extended.yaml

preflight:
	$(PYTHONPATH_SRC) $(PYTHON) -m env_auditor preflight benchmark/manifest.yaml

eval-mock:
	$(PYTHONPATH_SRC) $(PYTHON) -m env_auditor eval --modes preflight,single-prompt,agent-loop --model mock:noisy --out-dir experiments/results
