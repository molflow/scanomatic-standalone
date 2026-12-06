from collections.abc import Sequence
from multiprocessing import Pipe
from multiprocessing.connection import Connection
from typing import NamedTuple, Optional, Union
from unittest.mock import Mock

import pytest

from scanomatic.models.analysis_model import AnalysisModel
from scanomatic.models.factories.analysis_factories import AnalysisModelFactory
from scanomatic.models.factories.rpc_job_factory import RPC_Job_Model_Factory
from scanomatic.server.proc_effector import (
    ChildPipeEffector,
    ParentPipeEffector,
    ProcessEffector,
)


class EffectorInfo(NamedTuple):
    effector: ProcessEffector
    model: AnalysisModel


@pytest.fixture
def info() -> EffectorInfo:
    model = AnalysisModelFactory.create(email="me@you.we")
    job = RPC_Job_Model_Factory.create(content_model=model)
    return EffectorInfo(ProcessEffector(job), model)


@pytest.mark.parametrize("new_mail,success,mails", (
    (None, False, "me@you.we"),
    ("me@you.we", True, "me@you.we"),
    ("test@example.com", True, "me@you.we, test@example.com"),
    (["me@you.we", "test@example.com"], True, "me@you.we, test@example.com"),
))
def test_add_email(
    info: EffectorInfo,
    new_mail: Optional[Union[str, Sequence[str]]],
    success: bool,
    mails: str,
) -> None:
    assert info.effector.email(add=new_mail) is success
    assert info.model.email == mails


@pytest.mark.parametrize("new_mail,success,mails", (
    (None, False, "me@you.we"),
    ("me@you.we", True, ""),
    ("test@example.com", False, "me@you.we"),
))
def test_remove_email(
    info: EffectorInfo,
    new_mail: str | None,
    success: bool,
    mails: str,
) -> None:
    assert info.effector.email(remove=new_mail) is success
    assert info.model.email == mails


def test_pipe_processes_valid_messages_after_malformed_packets() -> None:
    local, remote = Pipe()
    calls: list[int] = []
    with local, remote:
        effector = ParentPipeEffector(local)
        effector.add_allowed_calls({"record": calls.append})
        remote.recv()
        remote.send(("record", (1,), {}))
        remote.send(None)
        remote.send(("record",))
        remote.send(("record", (), {1: "invalid keyword"}))
        remote.send(("record", (2,), {}))
        effector.poll()
    assert calls == [1, 2]


def test_child_pipe_can_wait_for_a_process_and_report_status() -> None:
    sender, receiver = Pipe()
    with sender, receiver:
        child = ChildPipeEffector(sender)
        parent = ParentPipeEffector(receiver)
        assert child.keepAlive
        child.sendStatus({"pid": 42, "messages": ["started"]})
        parent.poll()
        assert parent.status == {"pid": 42, "messages": ["started"]}


def test_pipe_buffer_keeps_arguments_across_failed_retries() -> None:
    connection = Mock(spec=Connection)
    connection.send.side_effect = BrokenPipeError()
    effector = ParentPipeEffector(connection)
    assert not effector.send("record", 7, label="original")
    effector._hasContact = True
    assert not effector.send("next")
    effector._hasContact = True
    connection.send.side_effect = None
    assert effector.send("last")
    assert connection.send.call_args_list[-3].args == (("next", (), {}),)
    assert connection.send.call_args_list[-2].args == (("record", (7,), {"label": "original"}),)
