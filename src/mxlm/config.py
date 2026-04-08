"""Configuration management."""
from dataclasses import dataclass, field
from pathlib import Path

import yaml


@dataclass
class Config:
    root: Path = field(default_factory=Path.cwd)
    base_url: str = "http://localhost:8080/v1"
    model: str = "mlx-community/gemma-4-31b-it-4bit"
    api_key: str = "not-needed"

    @property
    def data_dir(self) -> Path:
        return self.root / "data"

    @property
    def entries_dir(self) -> Path:
        return self.root / "entries"

    @property
    def wiki_dir(self) -> Path:
        return self.root / "wiki"

    @property
    def state_dir(self) -> Path:
        return self.root / ".mxlm"

    @property
    def config_file(self) -> Path:
        return self.state_dir / "config.yaml"

    def save(self):
        self.state_dir.mkdir(parents=True, exist_ok=True)
        with open(self.config_file, "w") as f:
            yaml.dump(
                {
                    "base_url": self.base_url,
                    "model": self.model,
                    "api_key": self.api_key,
                },
                f,
            )

    @classmethod
    def load(cls, root: Path | None = None) -> "Config":
        root = root or Path.cwd()
        config = cls(root=root)
        if config.config_file.exists():
            with open(config.config_file) as f:
                data = yaml.safe_load(f) or {}
            config.base_url = data.get("base_url", config.base_url)
            config.model = data.get("model", config.model)
            config.api_key = data.get("api_key", config.api_key)
        return config
