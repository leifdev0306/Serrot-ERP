"""Tests del módulo de administración de usuarios."""
from io import StringIO

from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import TestCase

from core.models import PerfilUsuario


class UsuariosViewsTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_user(username='admin-user', password='AdminPass!928')
        cls.admin.perfil.rol = 'ADMIN'
        cls.admin.perfil.save(update_fields=['rol'])
        cls.operator = User.objects.create_user(username='operator-user', password='OperatorPass!928')

    def test_usuario_module_is_admin_only_and_context_hides_link(self):
        self.client.force_login(self.operator)
        response = self.client.get('/usuarios/')
        self.assertEqual(response.status_code, 403)

        response = self.client.get('/contenedores/')
        self.assertNotContains(response, 'Gestión de Usuarios')

        accountant = User.objects.create_user(username='accountant-user', password='AccountantPass!928')
        accountant.perfil.rol = 'CONTADOR'
        accountant.perfil.save(update_fields=['rol'])
        self.client.force_login(accountant)
        response = self.client.get('/contenedores/')
        self.assertNotContains(response, 'href="/contenedores/nuevo/"')
        self.assertNotContains(response, 'href="/importar-excel/"')
        self.assertFalse(response.context['puede_crear_contenedor'])

        self.client.force_login(self.admin)
        response = self.client.get('/usuarios/')
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Gestión de Usuarios')
        self.assertTrue(response.context['puede_ver_usuarios'])

    def test_create_user_persists_password_and_selected_role(self):
        self.client.force_login(self.admin)
        response = self.client.post('/usuarios/crear/', {
            'username': 'new-user',
            'first_name': 'New',
            'last_name': 'User',
            'email': 'new@example.com',
            'rol': 'CONTADOR',
            'password': 'SerrotStrongPass!584',
            'password_confirm': 'SerrotStrongPass!584',
        })

        self.assertRedirects(response, '/usuarios/')
        user = User.objects.get(username='new-user')
        self.assertTrue(user.check_password('SerrotStrongPass!584'))
        self.assertEqual(user.perfil.rol, 'CONTADOR')

    def test_create_rejects_case_insensitive_duplicate_username(self):
        self.client.force_login(self.admin)
        response = self.client.post('/usuarios/crear/', {
            'username': 'OPERATOR-USER',
            'rol': 'OPERADOR',
            'password': 'SerrotStrongPass!584',
            'password_confirm': 'SerrotStrongPass!584',
        })

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Ya existe un usuario con ese nombre.')
        self.assertEqual(User.objects.filter(username__iexact='operator-user').count(), 1)

    def test_toggle_requires_post_and_cannot_deactivate_self(self):
        self.client.force_login(self.admin)
        response = self.client.get(f'/usuarios/{self.admin.pk}/toggle/')
        self.assertEqual(response.status_code, 405)

        response = self.client.post(f'/usuarios/{self.admin.pk}/toggle/')
        self.assertRedirects(response, '/usuarios/')
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.is_active)

    def test_edit_cannot_deactivate_or_demote_current_admin(self):
        self.client.force_login(self.admin)
        data = {
            'username': self.admin.username,
            'first_name': '',
            'last_name': '',
            'email': '',
            'rol': 'OPERADOR',
            'password': '',
            'is_active': '',
        }
        response = self.client.post(f'/usuarios/{self.admin.pk}/editar/', data)

        self.assertEqual(response.status_code, 200)
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.is_active)
        self.assertEqual(self.admin.perfil.rol, 'ADMIN')


class UserRoleCommandTest(TestCase):
    def test_create_roles_creates_missing_profiles_without_overwriting_existing_roles(self):
        superuser = User.objects.create_superuser(
            username='root-user',
            email='root@example.com',
            password='RootPass!928',
        )
        superuser.perfil.delete()
        operator = User.objects.create_user(username='existing-operator', password='OperatorPass!928')
        operator.perfil.rol = 'CONTADOR'
        operator.perfil.save(update_fields=['rol'])

        call_command('create_roles', stdout=StringIO())

        superuser.refresh_from_db()
        self.assertEqual(superuser.perfil.rol, 'ADMIN')
        self.assertEqual(operator.perfil.rol, 'CONTADOR')
        self.assertEqual(PerfilUsuario.objects.count(), User.objects.count())


class LoginRequiredMiddlewareTest(TestCase):
    def test_anonymous_request_is_redirected_by_fallback_middleware(self):
        response = self.client.get('/unprotected-route/')
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response['Location'], '/login/?next=/unprotected-route/')

    def test_login_route_remains_public(self):
        response = self.client.get('/login/')
        self.assertEqual(response.status_code, 200)
