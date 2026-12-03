import os
import uuid

import pytest

from plugin_services import PluginServices


@pytest.mark.skipif(os.name != 'nt', reason='Windows Credential Manager required')
def test_secret_roundtrip_separates_plugins_and_cleans_up():
    suffix=uuid.uuid4().hex
    first=PluginServices(None,'testa'+suffix)
    second=PluginServices(None,'testb'+suffix)
    try:
        assert first.get_secret('token') is None
        first.set_secret('token','\u6e2c\u8a66-value')
        assert first.get_secret('token')=='\u6e2c\u8a66-value'
        assert second.get_secret('token') is None
        assert not first.settings_path().exists()
        with pytest.raises(ValueError):first.set_secret('../token','value')
        with pytest.raises(ValueError):first.set_secret('token','x'*1025)
        assert first.get_secret('token')=='\u6e2c\u8a66-value'
        assert first.delete_secret('token') and not first.delete_secret('token')
    finally:
        first.delete_secret('token');second.delete_secret('token')
        first.close();second.close()
