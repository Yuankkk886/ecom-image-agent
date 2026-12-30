import tempfile
import unittest
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import auth, db
from app.api.routes import admin_router, public_router, router
from app.services import kb


class AuthTokenTests(unittest.TestCase):
    def test_authenticate_and_signed_token(self):
        admin = auth.authenticate("admin", "Admin@123456")
        self.assertIsNotNone(admin)
        self.assertEqual(admin.role, "admin")
        token = auth.create_session_token(admin)
        verified = auth.verify_session_token(token)
        self.assertEqual(verified.username, "admin")
        self.assertEqual(verified.role, "admin")
        self.assertIsNone(auth.verify_session_token(token + "tampered"))
        self.assertIsNone(auth.authenticate("admin", "wrong-password"))

    def test_employee_role(self):
        employee = auth.authenticate("employee", "Employee@123456")
        self.assertIsNotNone(employee)
        self.assertEqual(employee.role, "employee")


class RoutePermissionTests(unittest.TestCase):
    def setUp(self):
        app = FastAPI()
        app.include_router(public_router)
        app.include_router(router)
        app.include_router(admin_router)
        self.client = TestClient(app)

    def test_requires_login(self):
        self.assertEqual(self.client.get("/api/models").status_code, 401)
        self.assertEqual(self.client.get("/api/auth/me").status_code, 401)

    def test_login_and_employee_cannot_create_library(self):
        r = self.client.post("/api/auth/login", data={"username": "employee", "password": "Employee@123456"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["role"], "employee")
        self.assertEqual(self.client.get("/api/auth/me").status_code, 200)
        r = self.client.post("/api/kb/libraries", data={"name": "员工无权创建的库"})
        self.assertEqual(r.status_code, 403)
        self.assertIn("仅管理员", r.json()["detail"])

    def test_admin_login_can_access_models(self):
        r = self.client.post("/api/auth/login", data={"username": "admin", "password": "Admin@123456"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["role"], "admin")
        self.assertEqual(self.client.get("/api/models").status_code, 200)
        self.client.post("/api/auth/logout")
        self.assertEqual(self.client.get("/api/models").status_code, 401)


class TemplateStorageTests(unittest.TestCase):
    def test_default_custom_and_updated_templates(self):
        old_dir, old_path = db.DB_DIR, db.DB_PATH
        try:
            with tempfile.TemporaryDirectory() as tmp:
                db.DB_DIR = Path(tmp)
                db.DB_PATH = db.DB_DIR / "sessions.db"
                db.init_db()
                kb.ensure_default_libraries()
                kb.ensure_default_templates()
                libs = kb.list_libraries()
                self.assertTrue(all(row["has_template"] == 1 for row in libs))
                custom = kb.create_library("临时模板库", "test")
                tpl = kb.get_template(custom["lib_id"])
                self.assertIsNotNone(tpl)
                self.assertIn("资料名称", tpl["content"])
                updated = kb.update_template(
                    custom["lib_id"], "新模板.csv", "资料名称,内容\n示例,测试内容\n", updated_by="admin"
                )
                self.assertEqual(updated["filename"], "新模板.csv")
                self.assertEqual(updated["updated_by"], "admin")
                self.assertIn("测试内容", updated["content"])
        finally:
            db.DB_DIR, db.DB_PATH = old_dir, old_path


if __name__ == "__main__":
    unittest.main()
