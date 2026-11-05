"""The heuristics of potator.agent.entities on real-world commands and outputs."""

import pytest

from potator.agent.entities import actions, entities, error_signature, error_text, is_log_read, notice_lines

ACTIONS = [
    ("systemctl restart nginx", [("restart", "service nginx")]),
    ("systemctl enable --now postgresql.service", [("enable", "service postgresql")]),
    ("systemctl stop redis memcached", [("stop", "service redis"), ("stop", "service memcached")]),
    ("service apache2 reload", [("reload", "service apache2")]),
    ("systemctl status nginx", []),
    ("apt-get install -y nginx curl", [("install", "package nginx"), ("install", "package curl")]),
    ("apt -y remove apache2", [("remove", "package apache2")]),
    ("dnf install httpd", [("install", "package httpd")]),
    ("pacman -Syu --noconfirm git", [("install", "package git")]),
    ("apk add --no-cache openssl", [("install", "package openssl")]),
    ("pip install -r requirements.txt flask", [("install", "package flask")]),
    ("pip3 uninstall -y requests", [("remove", "package requests")]),
    ("npm install express", [("install", "package express")]),
    ("cargo install ripgrep", [("install", "package ripgrep")]),
    ("echo 'listen 8080;' > /etc/nginx/conf.d/app.conf", [("write", "file /etc/nginx/conf.d/app.conf")]),
    ("echo x >> notes.txt 2>&1", [("write", "file notes.txt")]),
    ("cat > /srv/app/index.html << 'EOF'\n<h1>hi</h1>\nEOF", [("write", "file /srv/app/index.html")]),
    ("echo ok | tee -a /etc/hosts", [("write", "file /etc/hosts")]),
    ("sed -i 's/80/8080/' /etc/nginx/sites-enabled/default", [("edit", "file /etc/nginx/sites-enabled/default")]),
    ("cp -r /etc/app /etc/app.bak", [("write", "file /etc/app.bak")]),
    ("mv a.conf /etc/app/a.conf", [("move", "file a.conf"), ("write", "file /etc/app/a.conf")]),
    ("mkdir -p /var/www/site", [("mkdir", "file /var/www/site")]),
    ("rm -rf /tmp/build", [("remove", "file /tmp/build")]),
    ("touch /var/log/app.log", [("write", "file /var/log/app.log")]),
    ("chmod 644 /etc/app/a.conf", [("chmod", "file /etc/app/a.conf")]),
    ("ls -la /etc > /dev/null", []),
    ("cat /etc/os-release", []),
    ("grep -n listen /etc/nginx/nginx.conf", []),
    ("curl -s http://localhost:8080/health", []),
]


@pytest.mark.parametrize(("cmd", "expected"), ACTIONS)
def test_actions(cmd, expected):
    assert actions(cmd) == expected


ENTITIES = [
    ("nginx -t --port 8081", "", {"port 8081"}),
    ("docker run -p 8080:80 nginx", "", {"port 8080"}),
    ("ss -ltnp", "LISTEN 0 511 0.0.0.0:80 0.0.0.0:*\nLISTEN 0 128 [::]:22 [::]:*", {"port 80", "port 22"}),
    ("curl -sI http://localhost/health", "HTTP/1.1 502 Bad Gateway\nServer: nginx", {"http /health 502"}),
    ("curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8080/", "200", {"http / 200"}),
    ("python app.py", "OSError: [Errno 98] Address already in use: 127.0.0.1:5000", {"port 5000"}),
    ("cat /etc/app.conf", "cat: /etc/app.conf: No such file or directory", {"file /etc/app.conf"}),
    ("date", "12:30:45 up 3 days", set()),
    ("echo started at 09:00:07", "started at 09:00:07", set()),
]


@pytest.mark.parametrize(("cmd", "out", "expected"), ENTITIES)
def test_entities(cmd, out, expected):
    assert entities(cmd, out) == expected


def test_entities_include_the_actions_and_the_service_of_a_status():
    assert entities("systemctl status nginx", "") == {"service nginx"}
    assert entities("apt-get install -y nginx", "") == {"package nginx"}


def test_error_text_rules():
    assert error_text("ls /nope", "ls: cannot access '/nope'", 2).endswith("[exit code: 2]")
    assert error_text("curl -sI http://x/", "HTTP/1.1 503 Service Unavailable", 0)
    assert error_text("make", "1 error generated.", 0)
    assert error_text("systemctl status nginx", "active (running)", 0) is None
    assert error_text("tail -n 50 /var/log/nginx/error.log", "2026/11/05 [error] 12#12: oops", 0) is None


def test_log_reads_are_recognised():
    assert is_log_read("tail -n 80 /var/log/nginx/error.log") and is_log_read("journalctl -u nginx -n 50")
    assert is_log_read("grep ERROR app.log") and not is_log_read("cat /etc/nginx/nginx.conf")


def test_error_signature_masks_digits():
    a = error_signature("psql -p 5432", "psql: connection refused on 127.0.0.1:5432\n[exit code: 2]", 2)
    b = error_signature("psql -p 5433", "psql: connection refused on 127.0.0.1:5433\n[exit code: 2]", 2)
    assert a == b and error_signature("grep x f", "", 1) != error_signature("cat f", "", 1)


def test_notice_lines():
    out = "Reading package lists...\nW: --force-yes is deprecated: use --allow-downgrades\nnote: restart required"
    assert notice_lines("apt-get install x", out) == [
        "W: --force-yes is deprecated: use --allow-downgrades",
        "note: restart required",
    ]
    assert notice_lines("journalctl -u x", "warning: noise") == []
