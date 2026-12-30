from .activity import ActivityMixin
from .agent_setup import AgentSetupMixin
from .api_coverage import ApiCoverageMixin
from .cli_surface import CliSurfaceMixin
from .connections import ConnectionsMixin
from .errors import ErrorsMixin
from .exec_files import ExecFilesMixin
from .golden import GoldenMixin
from .fixture import RuntimeFixture
from .telemetry_feedback import TelemetryFeedbackMixin


class Runtime(
    ActivityMixin,
    AgentSetupMixin,
    ApiCoverageMixin,
    CliSurfaceMixin,
    ConnectionsMixin,
    ErrorsMixin,
    ExecFilesMixin,
    GoldenMixin,
    TelemetryFeedbackMixin,
    RuntimeFixture,
):
    pass
