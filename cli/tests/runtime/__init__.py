from .agent_setup import AgentSetupMixin
from .api_coverage import ApiCoverageMixin
from .cli_surface import CliSurfaceMixin
from .errors import ErrorsMixin
from .exec_files import ExecFilesMixin
from .golden import GoldenMixin
from .fixture import RuntimeFixture
from .telemetry_feedback import TelemetryFeedbackMixin


class Runtime(
    AgentSetupMixin,
    ApiCoverageMixin,
    CliSurfaceMixin,
    ErrorsMixin,
    ExecFilesMixin,
    GoldenMixin,
    TelemetryFeedbackMixin,
    RuntimeFixture,
):
    pass
