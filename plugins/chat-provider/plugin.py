"""A document action executed in the existing host workspace."""

class Plugin:
    command_only = True
    def __init__(self, host): self.host = host
    def run(self): return self.host.invoke_tool('chat')
    def close(self): pass

def create_plugin(host, parent): return Plugin(host)
