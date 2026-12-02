class InputError(ValueError):
    """A rejected public document with an actionable location."""

    def __init__(self, location, message):
        self.location = location
        self.message = message
        super().__init__(f'{location}：{message}')
