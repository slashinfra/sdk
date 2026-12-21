from .api_coverage import ApiCoverageMixin
from .cli_surface import CliSurfaceMixin
from .svm_lifecycle import SvmLifecycleMixin
from .svm_get import SvmGetMixin
from .ports_forward import PortsForwardMixin
from .snapshots import SnapshotsMixin
from .schedules import SchedulesMixin
from .inbox import InboxMixin
from .credentials import CredentialsMixin
from .projects import ProjectsMixin
from .resources import ResourcesMixin
from .exec_files import ExecFilesMixin
from .images import ImagesMixin
from .terminal_shell import TerminalShellMixin
from .agent_setup import AgentSetupMixin
from .terminal import TerminalMixin
from .services import ServicesMixin
from .errors import ErrorsMixin
from .telemetry_feedback import TelemetryFeedbackMixin
from .ssh_setup import SshSetupMixin
from .skills import SkillsMixin
from .golden import GoldenMixin
from .fixture import RuntimeFixture


class Runtime(
    ApiCoverageMixin,
    CliSurfaceMixin,
    SvmLifecycleMixin,
    SvmGetMixin,
    PortsForwardMixin,
    SnapshotsMixin,
    SchedulesMixin,
    InboxMixin,
    CredentialsMixin,
    ProjectsMixin,
    ResourcesMixin,
    ExecFilesMixin,
    ImagesMixin,
    TerminalShellMixin,
    AgentSetupMixin,
    TerminalMixin,
    ServicesMixin,
    ErrorsMixin,
    TelemetryFeedbackMixin,
    SshSetupMixin,
    SkillsMixin,
    GoldenMixin,
    RuntimeFixture,
):
    pass
