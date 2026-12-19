"""The per repository settings in .claude/wt.json, read from the main checkout."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

from . import git

FILE = ".claude/wt.json"
DRIVER = "main-owned"
PLUGIN_ROOT = Path(__file__).resolve().parents[2]


class ConfigError(Exception):
    pass


def _strings(data, key) -> tuple:
    value = data.get(key, [])
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ConfigError(f"{FILE}: {key} must be a list of strings")
    return tuple(value)


@dataclass(frozen=True)
class Config:
    main_owned: tuple = ()
    after_merge: tuple = ()
    after_create: tuple = ()
    merged_elsewhere: tuple = ()
    env: dict = field(default_factory=dict)
    review: str = ""

    @classmethod
    def load(cls, main) -> "Config":
        path = Path(main) / FILE
        if not path.is_file():
            return cls()
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            raise ConfigError(f"{FILE} cannot be read: {error}")
        if not isinstance(data, dict):
            raise ConfigError(f"{FILE} must hold a JSON object")
        unknown = sorted(set(data) - {"mainOwned", "afterMerge", "afterCreate", "mergedElsewhere", "env", "review"})
        if unknown:
            raise ConfigError(f"{FILE}: unknown keys: {', '.join(unknown)}")
        env = data.get("env", {})
        if not isinstance(env, dict) or not all(isinstance(value, str) for value in env.values()):
            raise ConfigError(f"{FILE}: env must map names to strings")
        review = data.get("review", "")
        if not isinstance(review, str):
            raise ConfigError(f"{FILE}: review must be a path")
        return cls(
            main_owned=_strings(data, "mainOwned"),
            after_merge=_strings(data, "afterMerge"),
            after_create=_strings(data, "afterCreate"),
            merged_elsewhere=_strings(data, "mergedElsewhere"),
            env=env,
            review=review,
        )

    def environment(self, **extra) -> dict:
        return {**os.environ, **self.env, **extra}

    def owned_pathspecs(self) -> list:
        return [f":(glob){pattern}" for pattern in self.main_owned]

    def other_pathspecs(self) -> list:
        """Everything except the files only the main checkout owns."""
        return [".", *(f":(exclude,glob){pattern}" for pattern in self.main_owned)]

    def ensure_merge_driver(self, main) -> None:
        """A merge keeps the current branch's copy of a file marked merge=main-owned in .gitattributes."""
        if self.main_owned:
            git.output(main, "config", f"merge.{DRIVER}.name", "keep the files the main checkout owns")
            git.output(main, "config", f"merge.{DRIVER}.driver", "true")
