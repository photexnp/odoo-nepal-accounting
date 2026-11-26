from . import controllers
from . import models
from . import report
from . import wizard


def uninstall_hook(env):
    env.ref('account.group_account_manager').implied_ids -= env.ref('account.group_account_user')
