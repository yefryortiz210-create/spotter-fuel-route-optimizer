from locust import HttpUser, between, task


class RoutePlannerUser(HttpUser):
    wait_time = between(1, 3)

    @task
    def optimize_route(self):
        self.client.post(
            "/api/v1/routes/optimize/",
            json={
                "start": "New York, NY",
                "finish": "Chicago, IL",
                "initial_fuel_gallons": 50,
            },
        )