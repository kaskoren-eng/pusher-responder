import json, os, sys, pytest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import dashboard_server as ds

@pytest.fixture
def flask_client(tmp_path):
    test_entry = {
        "id": "test_client", "name": "Test", "port": 5999,
        "color": "#ff0000", "dir": str(tmp_path),
        "python": "python", "entry": "webhook_listener.py"
    }
    tmp_clients = str(tmp_path / "clients.json")
    with open(tmp_clients, "w") as f:
        json.dump([test_entry], f)
    original = ds.CLIENTS_PATH
    ds.CLIENTS_PATH = tmp_clients
    ds.app.config["TESTING"] = True
    with ds.app.test_client() as c:
        yield c, tmp_path
    ds.CLIENTS_PATH = original

def test_save_settings_writes_config(flask_client):
    c, tmp_path = flask_client
    r = c.post("/api/clients/test_client/settings",
               json={"openai_api_key": "sk-test", "max_comments_per_hour": 8,
                     "system_prompt": "Hello world"},
               content_type="application/json")
    assert r.status_code == 200
    assert r.get_json()["ok"] is True
    config = json.loads((tmp_path / "pusher_config.json").read_text())
    assert config["openai_api_key"] == "sk-test"
    assert config["max_comments_per_hour"] == 8
    assert (tmp_path / "prompts" / "system_prompt.txt").read_text() == "Hello world"

def test_save_settings_unknown_client(flask_client):
    c, _ = flask_client
    r = c.post("/api/clients/nobody/settings", json={}, content_type="application/json")
    assert r.status_code == 404

def test_save_settings_preserves_existing_config_keys(flask_client):
    c, tmp_path = flask_client
    # Pre-populate pusher_config.json with an existing key
    existing_config = {"telegram_chat_id": "existing-chat-123", "openai_model": "gpt-4o"}
    (tmp_path / "pusher_config.json").write_text(json.dumps(existing_config))
    # POST only a new key
    r = c.post("/api/clients/test_client/settings",
               json={"openai_api_key": "sk-new"},
               content_type="application/json")
    assert r.status_code == 200
    config = json.loads((tmp_path / "pusher_config.json").read_text())
    # Existing key must still be there
    assert config["telegram_chat_id"] == "existing-chat-123"
    assert config["openai_model"] == "gpt-4o"
    # New key must be added
    assert config["openai_api_key"] == "sk-new"

def test_create_client(flask_client, tmp_path):
    c, _ = flask_client
    new_dir = str(tmp_path / "new_agent")
    r = c.post("/api/clients",
               json={"name": "Brand New", "port": 5002, "color": "#e91e63",
                     "dir": new_dir, "python": "python", "entry": "webhook_listener.py",
                     "openai_api_key": "sk-new", "system_prompt": "Be helpful."},
               content_type="application/json")
    assert r.status_code == 200
    body = r.get_json()
    assert body["ok"] is True and "id" in body
    config = json.loads(open(os.path.join(new_dir, "pusher_config.json")).read())
    assert config["openai_api_key"] == "sk-new"
    prompt = open(os.path.join(new_dir, "prompts", "system_prompt.txt")).read()
    assert prompt == "Be helpful."
    clients_data = json.loads(open(ds.CLIENTS_PATH).read())
    assert any(c_["name"] == "Brand New" for c_ in clients_data)
