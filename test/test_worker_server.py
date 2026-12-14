import io
import json

from eegqc import worker_server


def test_worker_server_success(monkeypatch, capsys):
    request = {
        'task_id': 1,
        'stored_path': 'a.edf',
        'original_name': 'a.edf',
        'rule_set': 'default',
        'rule_hash': 'abc',
        'rule_path': 'default.yaml',
        'out_dir': 'out'
    }
    # 把load_config替换为lambda函数，相当于def lambda(path): return {'path': path}
    monkeypatch.setattr(worker_server, 'load_config', lambda path: {'path': path})
    # 同理run_task_file参数太多了就用**kwargs一次性全部接收，组成一个字典。
    monkeypatch.setattr(worker_server, 'run_task_file', lambda **kwargs: '/tmp/report.html') 
    # 这句把sys.stdin换成io.StringIO，并且把输入写死成了json.dumps(request) + '\n'
    monkeypatch.setattr(worker_server.sys, 'stdin', io.StringIO(json.dumps(request) + '\n'))

    worker_server.main()

    output = json.loads(capsys.readouterr().out)
    assert output == {'ok': True, 'report_path': '/tmp/report.html'}
