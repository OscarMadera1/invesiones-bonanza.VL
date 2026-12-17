from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from .models import Proveedor


class ProveedoresFase1Tests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='prov_user', password='secretpassword123')
        self.proveedor = Proveedor.objects.create(
            codigo='00456',
            nombre='Proveedor Test',
            direccion='Calle 10',
            telefono='3001234567',
        )

    def test_editar_proveedor_requiere_login(self):
        url = reverse('proveedores:editar_proveedor', args=[self.proveedor.id])
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 302)
        self.assertIn('/account/login/', resp['Location'])

    def test_codigo_y_telefono_preservan_ceros_iniciales(self):
        self.assertEqual(self.proveedor.codigo, '00456')
        self.assertEqual(self.proveedor.telefono, '3001234567')
