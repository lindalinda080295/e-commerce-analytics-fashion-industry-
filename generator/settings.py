"""Shared helpers: load the settings file and make random generators."""

from pathlib import Path

import numpy as np
import yaml

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "generator" / "config.yaml"


def load_config(path: Path = CONFIG_PATH) -> dict:
    """Read generator/config.yaml into a dictionary."""
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def make_rng(cfg: dict, step: int, part: int = 0) -> np.random.Generator:
    """Random generator for one step (and one part of it) of the simulation.

    Every step gets its own stream of random numbers, all made from the one seed.
    So changing step 8 does not change the customers made in step 5, which makes
    tuning much easier. Step numbers follow docs/generator_design.md, section 6.
    """
    return np.random.default_rng([cfg["seed"], step, part])
