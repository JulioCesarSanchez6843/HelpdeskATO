from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import Usuario
from apps.tickets.models import Ticket
from .models import Area, Categoria, Puesto, Sucursal

PASSWORD = "pw-segura-123"


class CatalogosTests(TestCase):
    def setUp(self):
        self.sucursal = Sucursal.objects.create(nombre="Central")
        self.admin = Usuario.objects.create_user("a@t.com", "Admin", PASSWORD, rol="SUPERADMIN")
        self.user = Usuario.objects.create_user("u@t.com", "User", PASSWORD, sucursal=self.sucursal)

    def test_usuario_normal_no_puede_crear_ni_ver(self):
        self.client.force_login(self.user)
        self.client.post(reverse("lista_areas"), {"nombre": "HACK"})
        self.assertFalse(Area.objects.filter(nombre="HACK").exists())
        self.assertEqual(self.client.get(reverse("lista_areas")).status_code, 403)

    def test_crud_de_los_tres_catalogos(self):
        self.client.force_login(self.admin)
        for clave, modelo in (("areas", Area), ("categorias", Categoria), ("puestos", Puesto)):
            self.client.post(reverse(f"lista_{clave}"), {"nombre": "  Uno   Dos "})
            registro = modelo.objects.get()
            self.assertEqual(registro.nombre, "Uno Dos")
            self.client.post(reverse(f"editar_{clave}", args=[registro.pk]), {"nombre": "Nuevo"})
            registro.refresh_from_db()
            self.assertEqual(registro.nombre, "Nuevo")
            self.client.post(reverse(f"eliminar_{clave}", args=[registro.pk]))
            self.assertFalse(modelo.objects.exists())

    def test_nombre_duplicado_no_da_error_500(self):
        Area.objects.create(nombre="Contabilidad")
        self.client.force_login(self.admin)
        r = self.client.post(reverse("lista_areas"), {"nombre": "contabilidad"}, follow=True)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Area.objects.count(), 1)
        self.assertContains(r, "Ya existe")

    def test_no_se_elimina_lo_que_esta_en_uso(self):
        area = Area.objects.create(nombre="Ventas")
        cat = Categoria.objects.create(nombre="Red")
        puesto = Puesto.objects.create(nombre="Jefe")
        Ticket.objects.create(titulo="t", descripcion="d", area=area, categoria=cat, creado_por=self.user)
        Usuario.objects.filter(pk=self.user.pk).update(puesto=puesto)
        self.client.force_login(self.admin)
        self.client.post(reverse("eliminar_areas", args=[area.pk]))
        self.client.post(reverse("eliminar_categorias", args=[cat.pk]))
        self.client.post(reverse("eliminar_puestos", args=[puesto.pk]))
        self.assertTrue(Area.objects.filter(pk=area.pk).exists())
        self.assertTrue(Categoria.objects.filter(pk=cat.pk).exists())
        self.assertTrue(Puesto.objects.filter(pk=puesto.pk).exists())

    def test_eliminar_solo_por_post(self):
        area = Area.objects.create(nombre="Ventas")
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse("eliminar_areas", args=[area.pk])).status_code, 405)

    def test_las_pantallas_de_lista_cargan(self):
        Area.objects.create(nombre="Ventas")
        self.client.force_login(self.admin)
        for clave in ("areas", "categorias", "puestos"):
            self.assertEqual(self.client.get(reverse(f"lista_{clave}")).status_code, 200)


class DesactivarSucursalTests(TestCase):
    def setUp(self):
        self.sucursal = Sucursal.objects.create(nombre="Norte")
        self.otra = Sucursal.objects.create(nombre="Sur")
        self.maestro = Usuario.objects.create_superuser("m@t.com", "Maestro", PASSWORD)
        self.super_en_norte = Usuario.objects.create_user(
            "s@t.com", "Super Norte", PASSWORD, rol="SUPERADMIN", sucursal=self.sucursal
        )
        self.activo = Usuario.objects.create_user(
            "a@t.com", "Activo", PASSWORD, sucursal=self.sucursal
        )
        self.de_sur = Usuario.objects.create_user(
            "d@t.com", "De Sur", PASSWORD, sucursal=self.otra
        )
        self.client.force_login(self.maestro)

    def test_desactiva_usuarios_y_conserva_tickets(self):
        ticket = Ticket.objects.create(
            titulo="t", descripcion="d", creado_por=self.activo, sucursal=self.sucursal
        )
        self.client.post(reverse("cambiar_estado_sucursal", args=[self.sucursal.pk]))
        for objeto in (self.sucursal, self.activo, self.super_en_norte, self.de_sur, ticket):
            objeto.refresh_from_db()
        self.assertFalse(self.sucursal.activa)
        self.assertFalse(self.activo.activo)
        self.assertEqual(self.activo.sucursal_id, self.sucursal.pk)
        self.assertTrue(self.super_en_norte.activo)
        self.assertTrue(self.de_sur.activo)
        self.assertEqual(ticket.estado, Ticket.Estado.ABIERTO)
        self.assertIsNone(ticket.cerrado_en)

    def test_activar_no_reactiva_usuarios(self):
        self.client.post(reverse("cambiar_estado_sucursal", args=[self.sucursal.pk]))
        self.client.post(reverse("cambiar_estado_sucursal", args=[self.sucursal.pk]))
        self.sucursal.refresh_from_db()
        self.activo.refresh_from_db()
        self.assertTrue(self.sucursal.activa)
        self.assertFalse(self.activo.activo)

    def test_no_activa_usuario_de_sucursal_inactiva(self):
        self.client.post(reverse("cambiar_estado_sucursal", args=[self.sucursal.pk]))
        self.client.post(reverse("cambiar_estado_usuario", args=[self.activo.pk]))
        self.activo.refresh_from_db()
        self.assertFalse(self.activo.activo)

class UnicidadPorSucursalTests(TestCase):
    def setUp(self):
        self.norte = Sucursal.objects.create(nombre="Norte")
        self.sur = Sucursal.objects.create(nombre="Sur")

    def test_repetido_en_misma_sucursal_ignorando_mayusculas_falla(self):
        for modelo in (Area, Categoria, Puesto):
            modelo.objects.create(nombre="Soporte", sucursal=self.norte)
            with self.assertRaises(IntegrityError):
                with transaction.atomic():
                    modelo.objects.create(nombre="soporte", sucursal=self.norte)

    def test_mismo_nombre_en_otra_sucursal_es_valido(self):
        for modelo in (Area, Categoria, Puesto):
            modelo.objects.create(nombre="Soporte", sucursal=self.norte)
            modelo.objects.create(nombre="Soporte", sucursal=self.sur)
            self.assertEqual(modelo.objects.filter(nombre="Soporte").count(), 2)


class PermisosCatalogosTests(TestCase):
    def setUp(self):
        self.sucursal = Sucursal.objects.create(nombre="Central")
        self.user = Usuario.objects.create_user("u@t.com", "User", PASSWORD, sucursal=self.sucursal)

    def test_anonimo_no_ve_las_listas(self):
        for clave in ("areas", "categorias", "puestos"):
            respuesta = self.client.get(reverse(f"lista_{clave}"))
            self.assertEqual(respuesta.status_code, 302)

    def test_usuario_normal_no_edita_ni_elimina(self):
        self.client.force_login(self.user)
        for clave, modelo in (("areas", Area), ("categorias", Categoria), ("puestos", Puesto)):
            registro = modelo.objects.create(nombre="Original")
            self.client.post(reverse(f"editar_{clave}", args=[registro.pk]), {"nombre": "HACK"})
            self.client.post(reverse(f"eliminar_{clave}", args=[registro.pk]))
            registro.refresh_from_db()
            self.assertEqual(registro.nombre, "Original")


class ValidacionCatalogosTests(TestCase):
    def setUp(self):
        self.admin = Usuario.objects.create_user("a@t.com", "Admin", PASSWORD, rol="SUPERADMIN")
        self.client.force_login(self.admin)

    def test_nombre_en_blanco_no_crea_registro(self):
        for clave, modelo in (("areas", Area), ("categorias", Categoria), ("puestos", Puesto)):
            respuesta = self.client.post(reverse(f"lista_{clave}"), {"nombre": "   "}, follow=True)
            self.assertEqual(respuesta.status_code, 200)
            self.assertFalse(modelo.objects.exists())

    def test_duplicado_en_categorias_y_puestos_no_da_error_500(self):
        for clave, modelo in (("categorias", Categoria), ("puestos", Puesto)):
            modelo.objects.create(nombre="Repetido")
            respuesta = self.client.post(
                reverse(f"lista_{clave}"), {"nombre": "repetido"}, follow=True
            )
            self.assertEqual(respuesta.status_code, 200)
            self.assertEqual(modelo.objects.count(), 1)

    def test_editar_a_nombre_existente_no_lo_duplica(self):
        Area.objects.create(nombre="Uno")
        otra = Area.objects.create(nombre="Dos")
        respuesta = self.client.post(
            reverse("editar_areas", args=[otra.pk]), {"nombre": "uno"}, follow=True
        )
        self.assertEqual(respuesta.status_code, 200)
        otra.refresh_from_db()
        self.assertEqual(otra.nombre, "Dos")


class PermisosSucursalTests(TestCase):
    def setUp(self):
        self.sucursal = Sucursal.objects.create(nombre="Norte")
        self.usuario = Usuario.objects.create_user(
            "u@t.com", "User", PASSWORD, sucursal=self.sucursal
        )
        self.companero = Usuario.objects.create_user(
            "c@t.com", "Companero", PASSWORD, sucursal=self.sucursal
        )
        self.maestro = Usuario.objects.create_superuser("m@t.com", "Maestro", PASSWORD)

    def test_usuario_normal_no_cambia_estado_de_sucursal(self):
        self.client.force_login(self.usuario)
        self.client.post(reverse("cambiar_estado_sucursal", args=[self.sucursal.pk]))
        self.sucursal.refresh_from_db()
        self.assertTrue(self.sucursal.activa)

    def test_usuario_normal_no_cambia_estado_de_otro_usuario(self):
        self.client.force_login(self.usuario)
        self.client.post(reverse("cambiar_estado_usuario", args=[self.companero.pk]))
        self.companero.refresh_from_db()
        self.assertTrue(self.companero.activo)

    def test_get_no_cambia_estado_de_sucursal(self):
        self.client.force_login(self.maestro)
        self.client.get(reverse("cambiar_estado_sucursal", args=[self.sucursal.pk]))
        self.sucursal.refresh_from_db()
        self.assertTrue(self.sucursal.activa)

    def test_maestro_alterna_estado_de_usuario_en_sucursal_activa(self):
        self.client.force_login(self.maestro)
        self.client.post(reverse("cambiar_estado_usuario", args=[self.companero.pk]))
        self.companero.refresh_from_db()
        self.assertFalse(self.companero.activo)
        self.client.post(reverse("cambiar_estado_usuario", args=[self.companero.pk]))
        self.companero.refresh_from_db()
        self.assertTrue(self.companero.activo)