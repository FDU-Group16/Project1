from services.common import create_app
from services.platform import install_errors
from services.m2 import api_applications, api_approvals

app = create_app("m2-api")
install_errors(app)
app.include_router(api_applications.router, prefix="/api/m2/v1")
app.include_router(api_approvals.router, prefix="/api/m2/v1")
