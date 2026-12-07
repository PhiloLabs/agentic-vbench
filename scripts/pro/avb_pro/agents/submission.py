"""Grade-only agent: hands Harbor a deliverable made outside the benchmark.

`./avb grade <task> <dir>` runs this agent instead of a model. It copies
`<dir>` into the task's output directory and does nothing else, so the
task's separate verifier grades whatever a web agent, a desktop tool or a
person produced, exactly as it would grade a benchmark run.
"""
from pathlib import Path

from harbor.agents.base import BaseAgent
from harbor.environments.base import BaseEnvironment
from harbor.models.agent.context import AgentContext

OUTPUT_DIR = "/workspace/output"


class Submission(BaseAgent):
    def __init__(self, *args, deliverable: str, **kwargs):
        self.deliverable = Path(deliverable).expanduser().resolve()
        if not self.deliverable.is_dir():
            raise ValueError(f"deliverable is not a directory: {self.deliverable}")
        super().__init__(*args, **kwargs)

    @staticmethod
    def name() -> str:
        return "avb-submission"

    def version(self) -> str:
        return "1.0.0"

    async def setup(self, environment: BaseEnvironment) -> None:
        pass

    async def run(
        self,
        instruction: str,
        environment: BaseEnvironment,
        context: AgentContext,
    ) -> None:
        await environment.exec(f"mkdir -p {OUTPUT_DIR}")
        await environment.upload_dir(self.deliverable, OUTPUT_DIR)
