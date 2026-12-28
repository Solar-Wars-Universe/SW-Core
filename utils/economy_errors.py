# Copyright (c) 2026 f4rsantos. All rights reserved.
# Unauthorized copying, modification, or distribution of this file,
# via any medium, is strictly prohibited without explicit written
# permission from the copyright holder. Contact: f4rsantos@gmail.com

class InsufficientResources(ValueError):
    def __init__(self, message: str, costs: dict):
        super().__init__(message)
        self.costs = dict(costs)


def economy_error(error: Exception, costs: dict) -> ValueError:
    message = str(error)
    if 'RESOURCE_INSUFFICIENT' in message:
        return InsufficientResources(message, costs)
    return ValueError(message)
