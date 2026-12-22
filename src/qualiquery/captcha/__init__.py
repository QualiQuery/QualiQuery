"""验证码求解层。注册表按 ``CaptchaKind`` 分派，每个求解器独立可测。"""

from qualiquery.captcha.base import (  # noqa: F401
    CaptchaKind,
    Challenge,
    Solution,
    Solver,
    SolveResult,
    get_solver,
    register,
)

