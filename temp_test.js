let graphZoom = 1;
let birthDatesVisible = false;

/* ═══════════════════════════════════════════════════════════════════
   MOT DE PASSE ADMINISTRATEUR (UNIFIÉ)
   Utilisé pour : afficher/modifier les dates de naissance ET la
   suppression de membres (Mode Admin). Changez-le ici une seule fois.
   ═══════════════════════════════════════════════════════════════════ */
var ADMIN_PASSWORD = 'admin1234';

/* ── Thème clair / sombre ── */
function applyTheme(theme){
  document.documentElement.setAttribute('data-theme', theme);
  var btn = document.getElementById('theme-btn');
  if (btn) btn.textContent = theme === 'dark' ? '☀️' : '🌙';
}
function toggleTheme(){
  var cur = document.documentElement.getAttribute('data-theme') || 'light';
  var next = cur === 'dark' ? 'light' : 'dark';
  try { localStorage.setItem('mng_theme', next); } catch(e){}
  applyTheme(next);
}
(function(){
  var saved = 'light';
  try { saved = localStorage.getItem('mng_theme') || 'light'; } catch(e){}
  applyTheme(saved);
})();

/* ── Internationalisation FR / AR ── */
var I18N = {
  tr: {
    nav_dashboard:"Panel",
    nav_calendar:"Takvim",
    nav_print:"Yazdır",
    nav_backup:"Yedekle",
    nav_licence:"Lisans",
    licence_info_title:"Lisans bilgilerini görüntüle",
    nav_example:"Örnek",
    nav_export_share:"Dışa aktar",
    nav_import_share:"İçe aktar",
    nav_fullscreen:"Tam ekran",
    nav_pyramid:"Piramit",
    filter_tree:"Ağacı filtrele",
    family_tree:"Soy ağacı",
    filter_by_name:"Ağacı ada göre filtrele",
    names_to_show:"Ağaçta gösterilecek adlar",
    apply_filter:"Filtreyi uygula",
    show_all:"Tümünü göster",
    current_filter:"Geçerli filtre",
    quick_select:"Hızlı seçim",
    select_member:"Bir üye seçin",
    new_member:"Yeni üye",
    birth_dates:"Doğum tarihleri",
    modify:"Düzenle",
    delete:"Sil",
    unlock_birth:"Doğum tarihini düzenle",
    add_member:"Üye ekle",
    first_name:"Ad",
    last_name:"Soyad",
    gsm:"Telefon",
    email:"E-posta",
    city:"Şehir",
    country:"İkamet ülkesi", nationalities:"Uyruk(lar)", add_nationality:"Ekle", d_nationalities:"Uyruk(lar)",
    university:"Üniversite / Fakülte",
    organization:"İş yeri",
    city_ar:"Şehir (Arapça)",
    country_ar:"Ülke (Arapça)",
    university_ar:"Üniversite (Arapça)",
    organization_ar:"İş yeri (Arapça)",
    profession:"Meslek",
    sex:"Cinsiyet",
    birth:"Doğum",
    death:"Ölüm",
    spouse_death:"Eşin ölümü",
    civil_status:"Medeni durum",
    father:"Baba",
    mother:"Anne",
    spouses:"Eşler",
    notes:"Notlar",
    member_photo:"Üye fotoğrafı",
    remove_photo:"Fotoğrafı kaldır",
    save:"Kaydet",
    new:"Yeni",
    members_registered:"Kayıtlı üyeler",
    overview:"Genel bakış",
    see_all:"Tümünü gör",
    members:"Üyeler",
    alive:"Yaşayan",
    couples:"Çiftler",
    generations:"Nesiller",
    search_ph:"Ad, meslek, telefon ara...",
    all:"Tümü",
    deceased:"Vefat edenler",
    men:"Erkekler",
    women:"Kadınlar",
    export_excel:"Excel'e aktar",
    import_excel:"Excel'den al",
    th_photo:"Fotoğraf",
    th_civil:"Medeni durum",
    th_actions:"İşlemler",
    marriage_dates:"Evlilik tarihleri",
    complete_tree:"Tam ağaç",
    ancestors:"Atalar",
    descendants:"Torunlar",
    asc_desc:"Atalar ve torunlar",
    siblings:"Kardeşler",
    connected:"Bağlantılı",
    tip_complete:"Tam ağacı göster",
    tip_ancestors:"Yalnızca ataları göster",
    tip_descendants:"Yalnızca torunları göster",
    tip_both:"Ataları ve torunları göster",
    tip_siblings:"Kardeşleri göster",
    tip_connected:"Tüm bağlantılı üyeleri göster",
    with_spouses:"Eşlerle",
    without_spouses:"Eşsiz",
    civil_on:"Medeni durum AÇIK",
    civil_off:"Medeni durum KAPALI",
    hide_deceased:"Vefat edenleri gizle",
    propose_ar:"Arapça öner",
    propose_fr:"Fransızca öner",
    first_name_ar:"Ad (Arapça)",
    last_name_ar:"Soyad (Arapça)",
    is_deceased:"Vefat etti",
    section_identity:"Kimlik",
    section_civil:"Medeni durum ve tarihler",
    section_family:"Aile",
    section_extra:"Ek bilgiler",
    profession_ar:"Meslek (Arapça)",
    notes_ar:"Notlar (Arapça)",
    tree_subtitle:"Etkileşimli soy ağacı",
    fs_title:"Soy ağacı",
    fs_reduce:"Küçült",
    fs_enlarge:"Büyüt",
    fs_normal:"Normal boyut",
    fs_print:"Yazdır",
    fs_close:"Kapat",
    admin_pwd_prompt:"Yönetici parolası:",
    admin_denied:"Erişim reddedildi",
    no_member:"Üye yok",
    children_with:"Şu eşten çocuklar:",
    filter_help:"Birden çok ad seçmek için Ctrl tuşunu basılı tutun.",
    ctrl_help:"Birden çok seçmek için Ctrl basılı tutun.",
    quick_spouse_add:"Yeni üye oluştur",
    auto_civil:"Otomatik",
    civil_auto_help:"Durumu evlilik/dulluktan çıkarmak için otomatik bırakın.",
    photo_fallback_label:"Fotoğraf",
    edit_action:"Düzenle",
    overview_link:"Genel bakış",
    resize_title:"Yeniden boyutlandır",
    result_count_suffix_one:"sonuç",
    result_count_suffix_many:"sonuç",
    filter_current_all:"Tümü",
    no_filter_match:"Eşleşen üye yok",
    etat_civil_celibataire:"Bekâr",
    etat_civil_marie:"Evli",
    etat_civil_mariee:"Evli",
    etat_civil_divorce:"Boşanmış",
    etat_civil_divorcee:"Boşanmış",
    etat_civil_veuf:"Dul",
    etat_civil_veuve:"Dul",
    etat_civil_separe:"Ayrı",
    etat_civil_separee:"Ayrı",
    etat_civil_decede:"Vefat etti",
    etat_civil_decedee:"Vefat etti",
    sex_male:"Erkek",
    sex_female:"Kadın",
    marriage_with:"Şununla evlilik:",
    members_lbl:"Üyeler",
    select_focus_member:"Bir üye seçin",
    scope_all_spouses:"Tam ağaç (eşlerle)",
    scope_all_no_spouses:"Tam ağaç (eşsiz)",
    scope_ancestors_spouses:"Atalar (eşlerle)",
    scope_ancestors_no_spouses:"Atalar (eşsiz)",
    scope_descendants_spouses:"Torunlar (eşlerle)",
    scope_descendants_no_spouses:"Torunlar (eşsiz)",
    scope_both_spouses:"Atalar ve torunlar (eşlerle)",
    scope_both_no_spouses:"Atalar ve torunlar (eşsiz)",
    deceased_show_label:"Vefat edenleri göster",
    with_spouses_lbl:"Eşlerle",
    without_spouses_lbl:"Eşsiz",
    help_title:"Yardım",
    help_sec_zoom:"🔍 Yakınlaştırma ve yazdırma",
    help_q_zoom_inout:"− ve + düğmeleri ne işe yarar?",
    help_a_zoom_inout:"− ve + düğmeleri ağaç görünümünü küçültür veya büyütür. Her tıklama yakınlaştırmayı 0,8 (küçült) veya 1,25 (büyüt) ile çarpar. Yakınlaştırma %20 ile %500 arasında sınırlıdır.",
    help_q_zoom_normal:"Normal / ⟲ düğmesi ne yapar?",
    help_a_zoom_normal:"Bu düğme ağacı orijinal boyutuna (%100 yakınlaştırma) sıfırlar. Yakınlaştırdıktan sonra varsayılan görünüme dönmek için kullanışlıdır.",
    help_q_print:"Ağacı nasıl yazdırırım?",
    help_a_print:"Çubuktaki Yazdır'a tıklayın. Yazdırma penceresi açılır. En iyi sonuç için Yatay yönü seçin ve arka plan yazdırmayı etkinleştirin.",
    help_sec_member:"👤 Üye ekleme / düzenleme",
    help_q_add:"Yeni bir üyeyi nasıl eklerim?",
    help_a_add:"Sol paneldeki Yeni üye'ye tıklayın. En az adı doldurup kaydedin. Ardından bir baba, anne ve bir veya birden çok eş atayabilirsiniz.",
    help_q_edit:"Mevcut bir üyeyi nasıl düzenlerim?",
    help_a_edit:"Açılır menüden üyeyi seçin veya ağaçtaki kartına tıklayın. Form otomatik dolar. İstediğiniz alanları düzenleyip Kaydet'e tıklayın.",
    help_q_photo:"Nasıl fotoğraf eklerim?",
    help_a_photo:"Üye formunda yükleme düğmesini kullanın veya görüntü dosyası yolunu girin. JPG, PNG ve WebP biçimleri kabul edilir.",
    help_q_spouse:"Birden çok eşi nasıl ilişkilendiririm?",
    help_a_spouse:"Formda, Eşler listesinde birden çok seçmek için Ctrl tuşunu basılı tutarak tıklayın. Her ilişki ağaçta mini bir kartla görünür.",
    help_q_delete:"Bir üyeyi nasıl silerim?",
    help_a_delete:"Üyeyi seçin ve Sil (🗑) düğmesine tıklayın. Onay istenir. Silme, ilişkili tüm bağlantıları otomatik olarak kaldırır.",
    help_sec_tree:"🌳 Soy ağacı",
    help_q_fullscreen:"Ağacı tam ekranda nasıl gösteririm?",
    help_a_fullscreen:"Çubuktaki Tam ekran (⛶) düğmesine tıklayın. Yakınlaştırabilir, yazdırabilir veya ✕ Kapat ya da Esc tuşuyla kapatabilirsiniz.",
    help_q_filter:"Ağacı soyada göre nasıl filtrelerim?",
    help_a_filter:"Sol sütundaki Ağacı filtrele panelini kullanın. Birden çok ad seçmek için Ctrl basılı tutun ve Filtreyi uygula'ya tıklayın.",
    help_q_scope:"Atalar, Torunlar, Ata+Torun ne demek?",
    help_a_scope:"Bu modlar ağacı bir üye etrafında merkezler. Atalar; ebeveynlerini ve büyükanne-büyükbabalarını gösterir. Torunlar; çocuklarını ve torunlarını gösterir. Ata+Torun ikisini birleştirir.",
    help_q_spouses_tree:"Ağaçta eşleri nasıl gösterir/gizlerim?",
    help_a_spouses_tree:"Görünüm modlarının altındaki Eşleri göster / Eşleri gizle düğmelerini kullanın. Eşler, partnerinin yanında mini kartlar olarak görünür.",
    help_sec_nav:"🗺 Gezinme",
    help_q_dashboard:"Panel nedir?",
    help_a_dashboard:"Panel genel istatistikleri gösterir: üyeler, erkek/kadın dağılımı, çiftler, nesiller, yaş piramidi ve aile rekorları.",
    help_q_calendar:"Takvim ne işe yarar?",
    help_a_calendar:"Takvim yaklaşan doğum günlerini ve evlilik yıldönümlerini listeler. İçinde bulunulan ayın etkinlikleri vurgulanır.",
    help_q_pyramid:"Yaş piramidi ne işe yarar?",
    help_a_pyramid:"Piramit, üyelerin yaş grubuna ve cinsiyete göre dağılımını yatay çubuklar halinde gösterir.",
    help_q_lang:"Dili nasıl değiştiririm?",
    help_a_lang:"Sağ üstteki dil menüsünü kullanın. Arayüz Fransızca, Arapça ve İngilizce arasında geçiş yapar. Arapça için sağdan sola moduna geçer.",
    help_q_theme:"Karanlık modu nasıl açarım?",
    help_a_theme:"Çubuktaki 🌙 düğmesine tıklayın. Uygulama açık ve koyu tema arasında geçiş yapar. Tercihiniz hatırlanır."
  },
  es: {
    nav_dashboard:"Panel",
    nav_calendar:"Calendario",
    nav_print:"Imprimir",
    nav_backup:"Copia de seguridad",
    nav_licence:"Licencia",
    licence_info_title:"Ver información de la licencia",
    nav_example:"Ejemplo",
    nav_export_share:"Exportar",
    nav_import_share:"Importar",
    nav_fullscreen:"Pantalla completa",
    nav_pyramid:"Pirámide",
    filter_tree:"Filtrar árbol",
    family_tree:"Árbol genealógico",
    filter_by_name:"Filtrar árbol por nombre",
    names_to_show:"Nombres a mostrar en el árbol",
    apply_filter:"Aplicar filtro",
    show_all:"Mostrar todo",
    current_filter:"Filtro actual",
    quick_select:"Selección rápida",
    select_member:"Seleccionar un miembro",
    new_member:"Nuevo miembro",
    birth_dates:"Fechas de nacimiento",
    modify:"Editar",
    delete:"Eliminar",
    unlock_birth:"Editar fecha de nacimiento",
    add_member:"Añadir un miembro",
    first_name:"Nombre",
    last_name:"Apellido",
    gsm:"Teléfono",
    email:"Correo electrónico",
    city:"Ciudad",
    country:"País de residencia", nationalities:"Nacionalidad(es)", add_nationality:"Agregar", d_nationalities:"Nacionalidad(es)",
    university:"Universidad / Facultad",
    organization:"Lugar de trabajo",
    city_ar:"Ciudad (árabe)",
    country_ar:"País (árabe)",
    university_ar:"Universidad (árabe)",
    organization_ar:"Trabajo (árabe)",
    profession:"Profesión",
    sex:"Sexo",
    birth:"Nacimiento",
    death:"Defunción",
    spouse_death:"Defunción del cónyuge",
    civil_status:"Estado civil",
    father:"Padre",
    mother:"Madre",
    spouses:"Cónyuges",
    notes:"Notas",
    member_photo:"Foto del miembro",
    remove_photo:"Quitar foto",
    save:"Guardar",
    new:"Nuevo",
    members_registered:"Miembros registrados",
    overview:"Resumen",
    see_all:"Ver todo",
    members:"Miembros",
    alive:"Vivos",
    couples:"Parejas",
    generations:"Generaciones",
    search_ph:"Buscar nombre, profesión, teléfono...",
    all:"Todos",
    deceased:"Fallecidos",
    men:"Hombres",
    women:"Mujeres",
    export_excel:"Exportar Excel",
    import_excel:"Importar Excel",
    th_photo:"Foto",
    th_civil:"Estado civil",
    th_actions:"Acciones",
    marriage_dates:"Fechas de matrimonio",
    complete_tree:"Árbol completo",
    ancestors:"Ascendientes",
    descendants:"Descendientes",
    asc_desc:"Ascendientes y descendientes",
    siblings:"Hermanos",
    connected:"Conectados",
    tip_complete:"Mostrar el árbol completo",
    tip_ancestors:"Mostrar solo ascendientes",
    tip_descendants:"Mostrar solo descendientes",
    tip_both:"Mostrar ascendientes y descendientes",
    tip_siblings:"Mostrar hermanos",
    tip_connected:"Mostrar todos los miembros conectados",
    with_spouses:"Con cónyuges",
    without_spouses:"Sin cónyuges",
    civil_on:"Estado civil SÍ",
    civil_off:"Estado civil NO",
    hide_deceased:"Ocultar fallecidos",
    propose_ar:"Sugerir árabe",
    propose_fr:"Sugerir francés",
    first_name_ar:"Nombre (árabe)",
    last_name_ar:"Apellido (árabe)",
    is_deceased:"Fallecido",
    section_identity:"Identidad",
    section_civil:"Estado civil y fechas",
    section_family:"Familia",
    section_extra:"Información adicional",
    profession_ar:"Profesión (árabe)",
    notes_ar:"Notas (árabe)",
    tree_subtitle:"Árbol genealógico interactivo",
    fs_title:"Árbol genealógico",
    fs_reduce:"Reducir",
    fs_enlarge:"Ampliar",
    fs_normal:"Tamaño normal",
    fs_print:"Imprimir",
    fs_close:"Cerrar",
    admin_pwd_prompt:"Contraseña de administrador:",
    admin_denied:"Acceso denegado",
    no_member:"Ningún miembro",
    children_with:"Hijos con",
    filter_help:"Mantén Ctrl para seleccionar varios nombres.",
    ctrl_help:"Mantén Ctrl para seleccionar varios.",
    quick_spouse_add:"Crear un nuevo miembro",
    auto_civil:"Automático",
    civil_auto_help:"Deja en automático para deducir el estado del matrimonio/viudez.",
    photo_fallback_label:"Foto",
    edit_action:"Editar",
    overview_link:"Resumen",
    resize_title:"Redimensionar",
    result_count_suffix_one:"resultado",
    result_count_suffix_many:"resultados",
    filter_current_all:"Todos",
    no_filter_match:"Ningún miembro coincide",
    etat_civil_celibataire:"Soltero/a",
    etat_civil_marie:"Casado",
    etat_civil_mariee:"Casada",
    etat_civil_divorce:"Divorciado",
    etat_civil_divorcee:"Divorciada",
    etat_civil_veuf:"Viudo",
    etat_civil_veuve:"Viuda",
    etat_civil_separe:"Separado",
    etat_civil_separee:"Separada",
    etat_civil_decede:"Fallecido",
    etat_civil_decedee:"Fallecida",
    sex_male:"Hombre",
    sex_female:"Mujer",
    marriage_with:"Matrimonio con",
    members_lbl:"Miembros",
    select_focus_member:"Seleccionar un miembro",
    scope_all_spouses:"Árbol completo (con cónyuges)",
    scope_all_no_spouses:"Árbol completo (sin cónyuges)",
    scope_ancestors_spouses:"Ascendientes (con cónyuges)",
    scope_ancestors_no_spouses:"Ascendientes (sin cónyuges)",
    scope_descendants_spouses:"Descendientes (con cónyuges)",
    scope_descendants_no_spouses:"Descendientes (sin cónyuges)",
    scope_both_spouses:"Ascendientes y descendientes (con cónyuges)",
    scope_both_no_spouses:"Ascendientes y descendientes (sin cónyuges)",
    deceased_show_label:"Mostrar fallecidos",
    with_spouses_lbl:"Con cónyuges",
    without_spouses_lbl:"Sin cónyuges",
    help_title:"Ayuda",
    help_sec_zoom:"🔍 Zoom e impresión",
    help_q_zoom_inout:"¿Para qué sirven los botones − y +?",
    help_a_zoom_inout:"Los botones − y + permiten reducir o ampliar la vista del árbol. Cada clic multiplica el zoom por 0,8 (reducir) o 1,25 (ampliar). El zoom está limitado entre 20% y 500%.",
    help_q_zoom_normal:"¿Qué hace el botón Normal / ⟲?",
    help_a_zoom_normal:"Este botón restablece el árbol a su tamaño original (zoom 100%). Útil tras acercar o alejar para volver a la vista predeterminada.",
    help_q_print:"¿Cómo imprimo el árbol?",
    help_a_print:"Haz clic en Imprimir en la barra. Se abre el cuadro de impresión. Para un mejor resultado, elige orientación Horizontal y activa la impresión de fondos.",
    help_sec_member:"👤 Añadir / editar un miembro",
    help_q_add:"¿Cómo añado un nuevo miembro?",
    help_a_add:"Haz clic en Nuevo miembro en el panel izquierdo. Rellena al menos el nombre y guarda. Luego podrás asignarle un padre, una madre y uno o varios cónyuges.",
    help_q_edit:"¿Cómo edito un miembro existente?",
    help_a_edit:"Selecciona el miembro en el menú desplegable o haz clic en su tarjeta del árbol. El formulario se rellena automáticamente. Edita los campos y haz clic en Guardar.",
    help_q_photo:"¿Cómo añado una foto?",
    help_a_photo:"En el formulario del miembro, usa el botón de carga o introduce la ruta del archivo de imagen. Se aceptan formatos JPG, PNG y WebP.",
    help_q_spouse:"¿Cómo asocio varios cónyuges?",
    help_a_spouse:"En el formulario, mantén Ctrl al hacer clic en la lista Cónyuges para seleccionar varios. Cada relación aparecerá en el árbol con una mini-tarjeta.",
    help_q_delete:"¿Cómo elimino un miembro?",
    help_a_delete:"Selecciona el miembro y haz clic en Eliminar (🗑). Se pedirá confirmación. Al eliminar se quitan automáticamente todas las relaciones asociadas.",
    help_sec_tree:"🌳 Árbol genealógico",
    help_q_fullscreen:"¿Cómo muestro el árbol en pantalla completa?",
    help_a_fullscreen:"Haz clic en el botón Pantalla completa (⛶) en la barra. Puedes hacer zoom, imprimir o cerrar con ✕ Cerrar o la tecla Esc.",
    help_q_filter:"¿Cómo filtro el árbol por apellido?",
    help_a_filter:"Usa el panel Filtrar árbol en la columna izquierda. Mantén Ctrl para seleccionar varios nombres y haz clic en Aplicar filtro.",
    help_q_scope:"¿Qué significan Ascendientes, Descendientes, Asc.+Desc.?",
    help_a_scope:"Estos modos centran el árbol en un miembro. Ascendientes muestra sus padres y abuelos. Descendientes muestra sus hijos y nietos. Asc.+Desc. combina ambos.",
    help_q_spouses_tree:"¿Cómo muestro u oculto los cónyuges en el árbol?",
    help_a_spouses_tree:"Usa los botones Mostrar cónyuges / Ocultar cónyuges bajo los modos de vista. Los cónyuges aparecen como mini-tarjetas junto a su pareja.",
    help_sec_nav:"🗺 Navegación",
    help_q_dashboard:"¿Qué es el Panel?",
    help_a_dashboard:"El panel muestra estadísticas globales: miembros, reparto hombres/mujeres, parejas, generaciones, pirámide de edades y récords familiares.",
    help_q_calendar:"¿Para qué sirve el Calendario?",
    help_a_calendar:"El calendario muestra los próximos cumpleaños y aniversarios de boda. Los eventos del mes actual se destacan.",
    help_q_pyramid:"¿Para qué sirve la Pirámide de edades?",
    help_a_pyramid:"La pirámide muestra la distribución de miembros por grupo de edad y sexo en barras horizontales.",
    help_q_lang:"¿Cómo cambio el idioma?",
    help_a_lang:"Usa el menú de idioma en la parte superior derecha. La interfaz cambia entre francés, árabe e inglés. Pasa a modo derecha-a-izquierda para el árabe.",
    help_q_theme:"¿Cómo activo el modo oscuro?",
    help_a_theme:"Haz clic en el botón 🌙 de la barra. La aplicación cambia entre tema claro y oscuro. Tu preferencia se guarda."
  },
  en: {
    help_title:"Help — Frequently asked questions",
    help_sec_zoom:"🔍 Zoom & Printing",
    help_q_zoom_inout:"What are the − and + buttons for?",
    help_a_zoom_inout:"The − and + buttons let you shrink or enlarge the tree display. Each click multiplies the zoom by 0.8 (shrink) or 1.25 (enlarge). Zoom is limited between 20% and 500%.",
    help_q_zoom_normal:"What does the Normal / ⟲ button do?",
    help_a_zoom_normal:"This button resets the tree to its original size (100% zoom). Useful after zooming in or out to return to the default view.",
    help_q_print:"How do I print the tree?",
    help_a_print:"Click Print in the toolbar. The print dialog opens. For best results, choose Landscape orientation and enable background printing.",
    help_sec_member:"👤 Adding / editing a member",
    help_q_add:"How do I add a new member?",
    help_a_add:"Click New member in the left panel. Fill in at least the first name, then save. You can then assign a father, a mother and one or more spouses.",
    help_q_edit:"How do I edit an existing member?",
    help_a_edit:"Select the member from the dropdown or click their card in the tree. The form fills in automatically. Edit the desired fields and click Save.",
    help_q_photo:"How do I add a photo?",
    help_a_photo:"In the member form, use the upload button or enter the image file path. JPG, PNG and WebP formats are accepted.",
    help_q_spouse:"How do I link several spouses?",
    help_a_spouse:"In the form, hold Ctrl while clicking in the Spouses list to select several. Each relationship will appear in the tree with a mini-card.",
    help_q_delete:"How do I delete a member?",
    help_a_delete:"Select the member, then click Delete (🗑). A confirmation will be requested. Deleting automatically removes all associated relationships.",
    help_sec_tree:"🌳 Family tree",
    help_q_fullscreen:"How do I show the tree in fullscreen?",
    help_a_fullscreen:"Click the Fullscreen button (⛶) in the toolbar. You can zoom, print or close with ✕ Close or the Esc key.",
    help_q_filter:"How do I filter the tree by family name?",
    help_a_filter:"Use the Filter tree panel in the left column. Hold Ctrl to select several names, then click Apply filter.",
    help_q_scope:"What do Ancestors, Descendants, Anc.+Desc. mean?",
    help_a_scope:"These modes center the tree on a member. Ancestors shows their parents and grandparents. Descendants shows their children and grandchildren. Anc.+Desc. combines both.",
    help_q_spouses_tree:"How do I show or hide spouses in the tree?",
    help_a_spouses_tree:"Use the Show spouses / Hide spouses buttons below the display modes. Spouses appear as mini-cards next to their partner.",
    help_sec_nav:"🗺 Navigation",
    help_q_dashboard:"What is the Dashboard?",
    help_a_dashboard:"The dashboard shows overall statistics: members, men/women split, couples, generations, age pyramid and family records.",
    help_q_calendar:"What is the Calendar for?",
    help_a_calendar:"The calendar lists upcoming birthdays and wedding anniversaries. Events of the current month are highlighted.",
    help_q_pyramid:"What is the Age pyramid for?",
    help_a_pyramid:"The pyramid shows the distribution of members by age group and sex as horizontal bars.",
    help_q_lang:"How do I change the language?",
    help_a_lang:"Use the language dropdown at the top right. The interface switches between French, Arabic and English. It switches to right-to-left mode for Arabic.",
    help_q_theme:"How do I enable dark mode?",
    help_a_theme:"Click the 🌙 button in the toolbar. The app switches between light and dark theme. Your preference is remembered.",
    nav_dashboard:"Dashboard",
    nav_calendar:"Calendar",
    nav_print:"Print",
    nav_backup:"Backup",
    nav_licence:"License",
    licence_info_title:"View license information",
    nav_example:"Example",
    nav_export_share:"Export",
    nav_import_share:"Import",
    nav_fullscreen:"Fullscreen",
    nav_pyramid:"Pyramid",
    filter_tree:"Filter tree",
    family_tree:"Family tree",
    filter_by_name:"Filter tree by name",
    names_to_show:"Names to show in the tree",
    apply_filter:"Apply filter",
    show_all:"Show all",
    current_filter:"Current filter",
    quick_select:"Quick select",
    select_member:"Select a member",
    new_member:"New member",
    birth_dates:"Birth dates",
    modify:"Edit",
    delete:"Delete",
    unlock_birth:"Edit birth date",
    add_member:"Add a member",
    first_name:"First name",
    last_name:"Last name",
    gsm:"Phone",
    email:"Email",
    city:"City",
    country:"Country of residence", nationalities:"Nationality(ies)", add_nationality:"Add", d_nationalities:"Nationality(ies)",
    university:"University / Faculty",
    organization:"Workplace",
    city_ar:"City (Arabic)",
    country_ar:"Country (Arabic)",
    university_ar:"University (Arabic)",
    organization_ar:"Workplace (Arabic)",
    profession:"Profession",
    sex:"Sex",
    birth:"Birth",
    death:"Death",
    spouse_death:"Spouse's death",
    civil_status:"Marital status",
    father:"Father",
    mother:"Mother",
    spouses:"Spouses",
    notes:"Notes",
    member_photo:"Member photo",
    remove_photo:"Remove photo",
    save:"Save",
    new:"New",
    members_registered:"Registered members",
    overview:"Overview",
    see_all:"See all",
    members:"Members",
    alive:"Alive",
    couples:"Couples",
    generations:"Generations",
    search_ph:"Search name, profession, phone...",
    all:"All",
    deceased:"Deceased",
    men:"Men",
    women:"Women",
    export_excel:"Export Excel",
    import_excel:"Import Excel",
    th_photo:"Photo",
    th_civil:"Marital status",
    th_actions:"Actions",
    marriage_dates:"Marriage dates",
    complete_tree:"Full tree",
    ancestors:"Ancestors",
    descendants:"Descendants",
    asc_desc:"Ancestors & descendants",
    siblings:"Siblings",
    connected:"Connected",
    tip_complete:"Show the full tree",
    tip_ancestors:"Show ancestors only",
    tip_descendants:"Show descendants only",
    tip_both:"Show ancestors and descendants",
    tip_siblings:"Show siblings",
    tip_connected:"Show all connected members",
    with_spouses:"With spouses",
    without_spouses:"Without spouses",
    civil_on:"Status ON",
    civil_off:"Status OFF",
    hide_deceased:"Hide deceased",
    propose_ar:"Suggest Arabic",
    propose_fr:"Suggest French",
    first_name_ar:"First name (Arabic)",
    last_name_ar:"Last name (Arabic)",
    is_deceased:"Deceased",
    section_identity:"Identity",
    section_civil:"Marital status & dates",
    section_family:"Family",
    section_extra:"Additional information",
    profession_ar:"Profession (Arabic)",
    notes_ar:"Notes (Arabic)",
    tree_subtitle:"Interactive family tree",
    fs_title:"Family tree",
    fs_reduce:"Reduce",
    fs_enlarge:"Enlarge",
    fs_normal:"Normal size",
    fs_print:"Print",
    fs_close:"Close",
    admin_pwd_prompt:"Administrator password:",
    admin_denied:"Access denied",
    no_member:"No member",
    children_with:"Children with",
    filter_help:"Hold Ctrl to select multiple names.",
    ctrl_help:"Hold Ctrl to select several.",
    quick_spouse_add:"Create a new member",
    auto_civil:"Automatic",
    civil_auto_help:"Leave on automatic to deduce status from marriage/widowhood.",
    photo_fallback_label:"Photo",
    edit_action:"Edit",
    overview_link:"Overview",
    resize_title:"Resize",
    result_count_suffix_one:"result",
    result_count_suffix_many:"results",
    filter_current_all:"All",
    no_filter_match:"No member matches",
    etat_civil_celibataire:"Single",
    etat_civil_marie:"Married",
    etat_civil_mariee:"Married",
    etat_civil_divorce:"Divorced",
    etat_civil_divorcee:"Divorced",
    etat_civil_veuf:"Widower",
    etat_civil_veuve:"Widow",
    etat_civil_separe:"Separated",
    etat_civil_separee:"Separated",
    etat_civil_decede:"Deceased",
    etat_civil_decedee:"Deceased",
    sex_male:"Male",
    sex_female:"Female",
    marriage_with:"Marriage with",
    members_lbl:"Members",
    select_focus_member:"Select a member",
    scope_all_spouses:"Full tree (with spouses)",
    scope_all_no_spouses:"Full tree (without spouses)",
    scope_ancestors_spouses:"Ancestors (with spouses)",
    scope_ancestors_no_spouses:"Ancestors (without spouses)",
    scope_descendants_spouses:"Descendants (with spouses)",
    scope_descendants_no_spouses:"Descendants (without spouses)",
    scope_both_spouses:"Ancestors & descendants (with spouses)",
    scope_both_no_spouses:"Ancestors & descendants (without spouses)",
    deceased_show_label:"Show deceased",
    with_spouses_lbl:"With spouses",
    without_spouses_lbl:"Without spouses",
    help_title:"Help"
  },
  fr: {
    nav_dashboard:"Tableau de bord", nav_calendar:"Calendrier", nav_print:"Imprimer",
    nav_backup:"Sauvegarder",
    nav_licence:"Licence", licence_info_title:"Voir les informations de licence", nav_example:"Exemple",
    nav_export_share:"Exporter", nav_import_share:"Importer",
    nav_fullscreen:"Plein écran", nav_pyramid:"Pyramide",
    filter_tree:"Filtrer l'arbre", family_tree:"Arbre familial",
    filter_by_name:"Filtre de l'arbre par nom", names_to_show:"Noms à afficher dans l'arbre",
    apply_filter:"Appliquer le filtre", show_all:"Afficher tous", current_filter:"Filtre actuel",
    quick_select:"Sélection rapide d'un membre", select_member:"Sélectionner un membre...",
    new_member:"Nouveau membre", birth_dates:"Dates naiss.", modify:"Modifier", delete:"Supprimer",
    unlock_birth:"Modifier date de naissance",
    add_member:"Ajouter un membre", first_name:"Prénom", last_name:"Nom", gsm:"GSM",
    email:"Email", city:"Ville", country:"Pays", university:"Université / Faculté", organization:"Organisme de travail",
    city_ar:"Ville (arabe)", country_ar:"Pays (arabe)", university_ar:"Université (arabe)", organization_ar:"Organisme (arabe)",
    profession:"Profession", sex:"Sexe", birth:"Naissance", death:"Décès",
    spouse_death:"Décès conjoint(e)", civil_status:"État civil", father:"Père", mother:"Mère",
    nationalities:"Nationalité(s)", add_nationality:"Ajouter", d_nationalities:"Nationalité(s)", country:"Pays de résidence",
    spouses:"Conjoint(e)s", notes:"Notes", member_photo:"Photo du membre",
    remove_photo:"Retirer la photo", save:"Enregistrer", new:"Nouveau",
    members_registered:"Membres enregistrés", overview:"Aperçu", see_all:"Tout voir →",
    members:"Membres", alive:"Vivants", couples:"Couples", generations:"Générations",
    search_ph:"🔍 Rechercher nom, profession, GSM...",
    all:"Tous", deceased:"Décédés", men:"Hommes", women:"Femmes",
    export_excel:"Exporter Excel", import_excel:"Importer Excel",
    th_photo:"Photo", th_civil:"État civil", th_actions:"Actions",
    marriage_dates:"Dates de mariage", complete_tree:"Arbre complet",
    ancestors:"Ascendants", descendants:"Enfants et petits-enfants", asc_desc:"Asc. + Desc.",
    siblings:"Frères et sœurs",
    connected:"Arbre entier du membre",
    tip_complete:"Afficher l'arbre généalogique entier",
    tip_ancestors:"Parents, grands-parents et lignée ascendante du membre choisi",
    tip_descendants:"Enfants, petits-enfants et toute la descendance du membre choisi",
    tip_both:"Ascendants et descendants réunis autour du membre choisi",
    tip_siblings:"Frères et sœurs (mêmes parents) du membre choisi",
    tip_connected:"Famille proche du membre choisi : 3 générations d'ascendants et de descendants",
    with_spouses:"Afficher conjoints", without_spouses:"Masquer conjoints",
    civil_on:"Etat civil ON", civil_off:"Etat civil OFF", hide_deceased:"Masquer décédés",
    propose_ar:"Proposer l'arabe", propose_fr:"Proposer le français", first_name_ar:"Prénom (arabe)", last_name_ar:"Nom (arabe)",
    is_deceased:"Décédé(e)",
    section_identity:"Identité", section_civil:"État civil & dates", section_family:"Liens familiaux", section_extra:"Notes & photo",
    profession_ar:"Profession (arabe)", notes_ar:"Notes (arabe)",
    /* Clés supplémentaires */
    tree_subtitle:"Arbre généalogique",
    fs_title:"Arbre familial",
    fs_reduce:"Réduire", fs_enlarge:"Agrandir", fs_normal:"Taille normale",
    fs_print:"Imprimer", fs_close:"✕ Fermer",
    admin_pwd_prompt:"Mot de passe administrateur :", admin_denied:"Accès refusé",
    no_member:"Aucun membre enregistré.",
    children_with:"Enfants avec",
    filter_help:"Maintenez Ctrl pour sélectionner plusieurs noms.",
    ctrl_help:"Maintenez Ctrl pour sélectionner plusieurs conjoints.",
    quick_spouse_add:"Créer un nouveau membre",
    auto_civil:"— Automatique —",
    civil_auto_help:"Laisser vide pour calcul automatique selon les conjoints.",
    photo_fallback_label:"Ou chemin de la photo sur votre PC",
    edit_action:"✏ Modifier",
    overview_link:"Tout voir →",
    resize_title:"Glisser pour redimensionner",
    result_count_suffix_one:"résultat", result_count_suffix_many:"résultats",
    filter_current_all:"Tous les noms",
    no_filter_match:"Aucun membre ne correspond au filtre sélectionné.",
    etat_civil_celibataire:"Célibataire",
    etat_civil_marie:"Marié", etat_civil_mariee:"Mariée",
    etat_civil_divorce:"Divorcé", etat_civil_divorcee:"Divorcée",
    etat_civil_veuf:"Veuf", etat_civil_veuve:"Veuve",
    etat_civil_separe:"Séparé", etat_civil_separee:"Séparée",
    etat_civil_decede:"Décédé", etat_civil_decedee:"Décédée",
    sex_male:"Homme", sex_female:"Femme",
    marriage_with:"Mariage avec",
    members_lbl:"membres",
    select_focus_member:"Choisir un membre pour le focus...",
    scope_all_spouses:"Arbre complet — avec conjoints",
    scope_all_no_spouses:"Arbre complet — sans conjoints",
    scope_ancestors_spouses:"Ascendants — avec conjoints",
    scope_ancestors_no_spouses:"Ascendants — sans conjoints",
    scope_descendants_spouses:"Descendants — avec conjoints",
    scope_descendants_no_spouses:"Descendants — sans conjoints",
    scope_both_spouses:"Asc. + Desc. — avec conjoints",
    scope_both_no_spouses:"Asc. + Desc. — sans conjoints",
    deceased_show_label:"† Décédés",
    with_spouses_lbl:"avec conjoints",
    without_spouses_lbl:"sans conjoints",
    /* Aide Q/R */
    help_title:"Aide — Questions fréquentes",
    help_sec_zoom:"🔍 Zoom & Impression",
    help_q_zoom_inout:"À quoi servent les boutons − et + ?",
    help_a_zoom_inout:"Les boutons − et + permettent de réduire ou d'agrandir l'affichage de l'arbre. Chaque clic multiplie le zoom par 0,8 (réduction) ou 1,25 (agrandissement). Le zoom est limité entre 20 % et 500 %.",
    help_q_zoom_normal:"À quoi sert le bouton Normal / ⟲ ?",
    help_a_zoom_normal:"Ce bouton remet l'arbre à sa taille d'origine (zoom 100 %). Utile après avoir zoomé ou dézoomé pour retrouver l'affichage par défaut.",
    help_q_print:"Comment imprimer l'arbre ?",
    help_a_print:"Cliquez sur Imprimer dans la barre. La boîte de dialogue d'impression s'ouvre. Pour un meilleur résultat, choisissez l'orientation Paysage et activez l'impression des arrière-plans.",
    help_sec_member:"👤 Ajouter / Modifier un membre",
    help_q_add:"Comment ajouter un nouveau membre ?",
    help_a_add:"Cliquez sur Nouveau membre dans le panneau gauche. Remplissez au minimum le prénom, puis enregistrez. Vous pourrez ensuite lui associer un père, une mère et un ou plusieurs conjoints.",
    help_q_edit:"Comment modifier un membre existant ?",
    help_a_edit:"Sélectionnez le membre dans le menu déroulant ou cliquez sur sa carte dans l'arbre. Le formulaire se remplit automatiquement. Modifiez les champs souhaités et cliquez sur Enregistrer.",
    help_q_photo:"Comment ajouter une photo ?",
    help_a_photo:"Dans le formulaire du membre, utilisez le bouton de téléversement ou saisissez le chemin du fichier image. Les formats JPG, PNG et WebP sont acceptés.",
    help_q_spouse:"Comment associer plusieurs conjoints ?",
    help_a_spouse:"Dans le formulaire, maintenez Ctrl en cliquant dans la liste Conjoint(e)s pour en sélectionner plusieurs. Chaque relation apparaîtra dans l'arbre avec une mini-carte.",
    help_q_delete:"Comment supprimer un membre ?",
    help_a_delete:"Sélectionnez le membre, puis cliquez sur Supprimer (🗑). Une confirmation vous sera demandée. La suppression retire automatiquement toutes les relations associées.",
    help_sec_tree:"🌳 Arbre généalogique",
    help_q_fullscreen:"Comment afficher l'arbre en plein écran ?",
    help_a_fullscreen:"Cliquez sur le bouton Plein écran (⛶) dans la barre. Vous pouvez zoomer, imprimer ou fermer avec ✕ Fermer ou la touche Échap.",
    help_q_filter:"Comment filtrer l'arbre par nom de famille ?",
    help_a_filter:"Utilisez le panneau Filtrer l'arbre dans la colonne gauche. Maintenez Ctrl pour sélectionner plusieurs noms, puis cliquez sur Appliquer le filtre.",
    help_q_scope:"Que signifient Ascendants, Descendants, Asc.+Desc. ?",
    help_a_scope:"Ces modes centrent l'arbre sur un membre. Ascendants affiche ses parents et grands-parents. Descendants affiche ses enfants et petits-enfants. Asc.+Desc. combine les deux.",
    help_q_spouses_tree:"Comment afficher ou masquer les conjoints dans l'arbre ?",
    help_a_spouses_tree:"Utilisez les boutons Afficher conjoints / Masquer conjoints sous les modes d'affichage. Les conjoints apparaissent en mini-cartes accolées à leur partenaire.",
    help_sec_nav:"🗺 Navigation",
    help_q_dashboard:"Qu'est-ce que le Tableau de bord ?",
    help_a_dashboard:"Le tableau de bord affiche des statistiques globales : membres, répartition hommes/femmes, couples, générations, pyramide des âges et records familiaux.",
    help_q_calendar:"À quoi sert le Calendrier ?",
    help_a_calendar:"Le calendrier liste les anniversaires et anniversaires de mariage à venir. Les événements du mois en cours sont mis en avant.",
    help_q_pyramid:"À quoi sert la Pyramide des âges ?",
    help_a_pyramid:"La pyramide affiche la distribution des membres par tranche d'âge et par sexe sous forme de barres horizontales.",
    help_q_lang:"Comment changer la langue (Français / Arabe) ?",
    help_a_lang:"Cliquez sur le bouton ع (ou FR) dans la barre en haut à droite pour basculer entre le français et l'arabe. L'interface passe en mode droite-à-gauche pour l'arabe.",
    help_q_theme:"Comment activer le mode sombre ?",
    help_a_theme:"Cliquez sur le bouton 🌙 dans la barre. L'application bascule entre le thème clair et sombre. Votre préférence est mémorisée.",
  },
  ar: {
    nav_dashboard:"لوحة القيادة", nav_calendar:"التقويم", nav_print:"طباعة",
    nav_backup:"نسخ احتياطي",
    nav_licence:"الترخيص", licence_info_title:"عرض معلومات الترخيص", nav_example:"مثال",
    nav_export_share:"تصدير", nav_import_share:"استيراد",
    nav_fullscreen:"ملء الشاشة", nav_pyramid:"الهرم السكاني",
    filter_tree:"تصفية الشجرة", family_tree:"شجرة العائلة",
    filter_by_name:"تصفية الشجرة حسب اللقب", names_to_show:"الألقاب المراد عرضها في الشجرة",
    apply_filter:"تطبيق التصفية", show_all:"عرض الجميع", current_filter:"التصفية الحالية",
    quick_select:"اختيار سريع لعضو", select_member:"اختر عضواً...",
    new_member:"عضو جديد", birth_dates:"تواريخ الميلاد", modify:"تعديل", delete:"حذف",
    unlock_birth:"تعديل تاريخ الميلاد",
    add_member:"إضافة عضو", first_name:"الاسم", last_name:"اللقب", gsm:"الهاتف",
    email:"البريد الإلكتروني", city:"المدينة", country:"البلد", university:"الجامعة / الكلية", organization:"جهة العمل",
    city_ar:"المدينة (عربي)", country_ar:"البلد (عربي)", university_ar:"الجامعة (عربي)", organization_ar:"جهة العمل (عربي)",
    profession:"المهنة", sex:"الجنس", birth:"تاريخ الميلاد", death:"تاريخ الوفاة",
    spouse_death:"وفاة الزوج/ة", civil_status:"الحالة المدنية", father:"الأب", mother:"الأم",
    nationalities:"الجنسية (الجنسيات)", add_nationality:"إضافة", d_nationalities:"الجنسية", country:"بلد الإقامة",
    spouses:"الزوج/ة (الأزواج)", notes:"ملاحظات", member_photo:"صورة العضو",
    remove_photo:"إزالة الصورة", save:"حفظ", new:"جديد",
    members_registered:"الأعضاء المسجلون", overview:"نظرة عامة", see_all:"عرض الكل ←",
    members:"الأعضاء", alive:"الأحياء", couples:"الأزواج", generations:"الأجيال",
    search_ph:"🔍 ابحث بالاسم، المهنة، الهاتف...",
    all:"الكل", deceased:"المتوفون", men:"الرجال", women:"النساء",
    export_excel:"تصدير Excel", import_excel:"استيراد Excel",
    th_photo:"الصورة", th_civil:"الحالة المدنية", th_actions:"إجراءات",
    marriage_dates:"تواريخ الزواج", complete_tree:"الشجرة الكاملة",
    ancestors:"الأجداد", descendants:"الأبناء والأحفاد", asc_desc:"أجداد + أحفاد",
    siblings:"الإخوة والأخوات",
    connected:"شجرة العضو كاملة",
    tip_complete:"عرض شجرة الأنساب كاملة",
    tip_ancestors:"الآباء والأجداد وسلسلة النسب الصاعدة للعضو المختار",
    tip_descendants:"الأبناء والأحفاد وكل ذرية العضو المختار",
    tip_both:"الأجداد والأحفاد مجتمعين حول العضو المختار",
    tip_siblings:"إخوة وأخوات العضو المختار (نفس الوالدين)",
    tip_connected:"العائلة القريبة للعضو المختار: ٣ أجيال صعوداً ونزولاً",
    with_spouses:"إظهار الأزواج", without_spouses:"إخفاء الأزواج",
    civil_on:"الحالة المدنية مفعّلة", civil_off:"الحالة المدنية معطّلة",
    hide_deceased:"إخفاء المتوفين",
    propose_ar:"اقتراح العربية", propose_fr:"اقتراح الفرنسية", first_name_ar:"الاسم (عربي)", last_name_ar:"اللقب (عربي)",
    is_deceased:"متوفى/ة",
    section_identity:"الهوية", section_civil:"الحالة المدنية والتواريخ", section_family:"الروابط العائلية", section_extra:"ملاحظات وصورة",
    profession_ar:"المهنة (عربي)", notes_ar:"ملاحظات (عربي)",
    /* Clés supplémentaires */
    tree_subtitle:"شجرة الأنساب",
    fs_title:"شجرة العائلة",
    fs_reduce:"تصغير", fs_enlarge:"تكبير", fs_normal:"الحجم الأصلي",
    fs_print:"طباعة", fs_close:"✕ إغلاق",
    admin_pwd_prompt:"كلمة مرور المدير:", admin_denied:"وصول مرفوض",
    no_member:"لا يوجد عضو مسجل.",
    children_with:"أبناء مع",
    filter_help:"اضغط Ctrl لاختيار عدة ألقاب.",
    ctrl_help:"اضغط Ctrl لاختيار عدة أزواج.",
    quick_spouse_add:"إنشاء عضو جديد",
    auto_civil:"— تلقائي —",
    civil_auto_help:"اتركه فارغاً للحساب التلقائي حسب الأزواج.",
    photo_fallback_label:"أو مسار الصورة على حاسوبك",
    edit_action:"✏ تعديل",
    overview_link:"عرض الكل ←",
    resize_title:"اسحب لتغيير الحجم",
    result_count_suffix_one:"نتيجة", result_count_suffix_many:"نتائج",
    filter_current_all:"كل الألقاب",
    no_filter_match:"لا يوجد عضو يطابق التصفية المختارة.",
    etat_civil_celibataire:"أعزب/عزباء",
    etat_civil_marie:"متزوج", etat_civil_mariee:"متزوجة",
    etat_civil_divorce:"مطلق", etat_civil_divorcee:"مطلقة",
    etat_civil_veuf:"أرمل", etat_civil_veuve:"أرملة",
    etat_civil_separe:"منفصل", etat_civil_separee:"منفصلة",
    etat_civil_decede:"متوفى", etat_civil_decedee:"متوفاة",
    sex_male:"ذكر", sex_female:"أنثى",
    marriage_with:"زواج مع",
    members_lbl:"أعضاء",
    select_focus_member:"اختر عضواً للتركيز...",
    scope_all_spouses:"الشجرة الكاملة — مع الأزواج",
    scope_all_no_spouses:"الشجرة الكاملة — بدون أزواج",
    scope_ancestors_spouses:"الأجداد — مع الأزواج",
    scope_ancestors_no_spouses:"الأجداد — بدون أزواج",
    scope_descendants_spouses:"الأحفاد — مع الأزواج",
    scope_descendants_no_spouses:"الأحفاد — بدون أزواج",
    scope_both_spouses:"أجداد + أحفاد — مع الأزواج",
    scope_both_no_spouses:"أجداد + أحفاد — بدون أزواج",
    deceased_show_label:"† المتوفون",
    with_spouses_lbl:"مع الأزواج",
    without_spouses_lbl:"بدون أزواج",
    /* Aide Q/R */
    help_title:"المساعدة — الأسئلة الشائعة",
    help_sec_zoom:"🔍 التكبير والطباعة",
    help_q_zoom_inout:"ما فائدة زري − و+ ؟",
    help_a_zoom_inout:"زر − يصغّر الشجرة والزر + يكبّرها. كل نقرة تضرب التكبير في 0.8 (تصغير) أو 1.25 (تكبير). يتراوح التكبير بين 20% و500%.",
    help_q_zoom_normal:"ما فائدة زر أصلي / ⟲ ؟",
    help_a_zoom_normal:"يعيد هذا الزر الشجرة إلى حجمها الأصلي (100%). مفيد بعد التكبير أو التصغير للعودة إلى العرض الافتراضي.",
    help_q_print:"كيف أطبع الشجرة ؟",
    help_a_print:"انقر على زر الطباعة في الشريط. تفتح نافذة الطباعة. للحصول على أفضل نتيجة، اختر الاتجاه الأفقي وفعّل طباعة الخلفيات.",
    help_sec_member:"👤 إضافة / تعديل عضو",
    help_q_add:"كيف أضيف عضواً جديداً ؟",
    help_a_add:"انقر على زر عضو جديد في اللوحة اليسرى. أدخل الاسم على الأقل ثم احفظ. يمكنك بعد ذلك إضافة الأب والأم والأزواج.",
    help_q_edit:"كيف أعدّل عضواً موجوداً ؟",
    help_a_edit:"اختر العضو من القائمة المنسدلة أو انقر على بطاقته في الشجرة. يمتلئ النموذج تلقائياً. عدّل الحقول المطلوبة وانقر على حفظ.",
    help_q_photo:"كيف أضيف صورة ؟",
    help_a_photo:"في نموذج العضو، استخدم زر الرفع أو أدخل مسار الصورة على جهازك. الصيغ المقبولة: JPG وPNG وWebP.",
    help_q_spouse:"كيف أضيف أكثر من زوج/زوجة ؟",
    help_a_spouse:"في النموذج، اضغط Ctrl أثناء النقر في قائمة الأزواج لاختيار أكثر من واحد. تظهر كل علاقة في الشجرة ببطاقة صغيرة.",
    help_q_delete:"كيف أحذف عضواً ؟",
    help_a_delete:"اختر العضو ثم انقر على زر الحذف (🗑). ستُطلب منك تأكيد الحذف. تُزال تلقائياً جميع علاقات القرابة المرتبطة.",
    help_sec_tree:"🌳 شجرة العائلة",
    help_q_fullscreen:"كيف أعرض الشجرة على كامل الشاشة ؟",
    help_a_fullscreen:"انقر على زر ملء الشاشة (⛶) في الشريط. يمكنك التكبير والطباعة أو الإغلاق بالزر ✕ إغلاق أو بمفتاح Échap.",
    help_q_filter:"كيف أصفّي الشجرة حسب اللقب ؟",
    help_a_filter:"استخدم لوحة تصفية الشجرة في العمود الأيسر. اضغط Ctrl لاختيار عدة ألقاب ثم انقر على تطبيق التصفية.",
    help_q_scope:"ما معنى أجداد / أحفاد / أجداد+أحفاد ؟",
    help_a_scope:"هذه الأوضاع تمركز الشجرة على عضو محدد. الأجداد يعرض والديه وأجداده. الأحفاد يعرض أبناءه وأحفاده. أجداد+أحفاد يجمع الاثنين.",
    help_q_spouses_tree:"كيف أظهر أو أخفي الأزواج في الشجرة ؟",
    help_a_spouses_tree:"استخدم زري إظهار الأزواج / إخفاء الأزواج. يظهر الأزواج ببطاقات صغيرة ملاصقة لشريكهم.",
    help_sec_nav:"🗺 التنقل",
    help_q_dashboard:"ما هي لوحة القيادة ؟",
    help_a_dashboard:"تعرض لوحة القيادة إحصاءات عامة: الأعضاء، توزيع الذكور والإناث، الأزواج، الأجيال، هرم الأعمار والأرقام القياسية العائلية.",
    help_q_calendar:"ما فائدة التقويم ؟",
    help_a_calendar:"يعرض التقويم أعياد الميلاد وذكريات الزواج القادمة لجميع الأعضاء. تُبرز أحداث الشهر الحالي.",
    help_q_pyramid:"ما فائدة هرم الأعمار ؟",
    help_a_pyramid:"يعرض الهرم توزيع الأعضاء حسب الفئة العمرية والجنس على شكل أشرطة أفقية.",
    help_q_lang:"كيف أغيّر اللغة (فرنسية / عربية) ؟",
    help_a_lang:"انقر على الزر ع (أو FR) في الشريط العلوي للتبديل بين الفرنسية والعربية. تنتقل الواجهة تلقائياً إلى الاتجاه من اليمين لليسار في العربية.",
    help_q_theme:"كيف أفعّل الوضع الداكن ؟",
    help_a_theme:"انقر على الزر 🌙 في الشريط. تتبدل التطبيق بين المظهر الفاتح والداكن وتُحفظ تفضيلاتك.",
  }
};
var UI_I18N = {
  fr:{
    unlock_birth_title:"Saisir le mot de passe pour modifier la date de naissance", photo_path_example:"Exemple : C:\\Users\\Admin\\Pictures\\photo.jpg",
    export_excel_title:"Télécharger tous les membres au format Excel", import_excel_title:"Importer des membres depuis un fichier Excel",
    fs_close_title:"Fermer (Échap)", backup_title:"Créer une copie de sauvegarde de la base", demo_title:"Démonstration",
    export_share_title:"Exporter mes contributions pour les partager", import_share_title:"Importer les contributions d'un proche", more_options:"Plus d'options",
    prophet_tree_title:"Arbre du Prophète Mohamed ﷺ", language_title:"Langue", theme_title:"Basculer clair / sombre",
    admin_access:"Accès administrateur", admin_active:"Admin actif", admin_pwd_placeholder:"Mot de passe admin...", admin_pwd_incorrect:"Mot de passe incorrect.", cancel:"Annuler", confirm:"Confirmer",
    backup_confirm:"Créer une sauvegarde de la base de données maintenant ?",
    excel_import_confirm_prefix:"Importer le fichier « ", excel_import_confirm_suffix:" » ? Les membres existants ayant le même ID seront mis à jour.",
    demo_load_confirm:"Charger l'arbre de DÉMONSTRATION ?\n\n⚠️ Cela AJOUTE des membres fictifs (famille FOULEN) à votre base. Utile pour découvrir le logiciel. Vous pourrez les supprimer ensuite.",
    demo_load_success_suffix:" membres de démonstration (famille FOULEN) ajoutés.", demo_load_failed:"Échec du chargement.",
    demo_delete_confirm:"Supprimer les membres de démonstration (FOULEN, BENNANI, TRABELSI, JEBALI) ?\n\nSeuls les membres ajoutés via le bouton Exemple seront supprimés.",
    demo_delete_success_suffix:" membre(s) de démonstration supprimé(s).", demo_delete_failed:"Échec de la suppression.",
    js_error_prefix:"Erreur : ", admin_delete_prefix:"⚠️ Supprimer définitivement ", admin_delete_suffix:" membre(s) ?\n\n  • ", admin_delete_final:"\n\nCette action est irréversible.", delete_error:"Erreur lors de la suppression.", network_error:"Erreur réseau.", select_member_first:"Sélectionnez d’abord un membre dans la liste déroulante."
  },
  ar:{
    unlock_birth_title:"أدخل كلمة المرور لتعديل تاريخ الميلاد", photo_path_example:"مثال: C:\\Users\\Admin\\Pictures\\photo.jpg",
    export_excel_title:"تنزيل جميع الأعضاء بتنسيق Excel", import_excel_title:"استيراد الأعضاء من ملف Excel",
    fs_close_title:"إغلاق (Esc)", backup_title:"إنشاء نسخة احتياطية من قاعدة البيانات", demo_title:"عرض تجريبي",
    export_share_title:"تصدير مساهماتي لمشاركتها", import_share_title:"استيراد مساهمات أحد الأقارب", more_options:"خيارات إضافية",
    prophet_tree_title:"شجرة النبي محمد ﷺ", language_title:"اللغة", theme_title:"التبديل بين الفاتح والداكن",
    admin_access:"وصول المدير", admin_active:"المدير مفعل", admin_pwd_placeholder:"كلمة مرور المدير...", admin_pwd_incorrect:"كلمة المرور غير صحيحة.", cancel:"إلغاء", confirm:"تأكيد",
    backup_confirm:"إنشاء نسخة احتياطية من قاعدة البيانات الآن؟",
    excel_import_confirm_prefix:"استيراد الملف « ", excel_import_confirm_suffix:" » ؟ سيتم تحديث الأعضاء الموجودين الذين لديهم نفس المعرّف.",
    demo_load_confirm:"تحميل شجرة تجريبية؟\n\n⚠️ سيؤدي ذلك إلى إضافة أفراد وهميين (عائلة فولان) إلى قاعدتك. مفيد لاكتشاف البرنامج. يمكنك حذفهم لاحقًا.",
    demo_load_success_suffix:" فردًا تجريبيًا (عائلة فولان) تمت إضافتهم.", demo_load_failed:"فشل التحميل.",
    demo_delete_confirm:"حذف أفراد المثال التجريبي (فولان، بناني، الطرابلسي، الجبالي)؟\n\nسيتم حذف جميع الأفراد الذين أُضيفوا عبر زر «مثال» فقط.",
    demo_delete_success_suffix:" فرد(أفراد) من المثال التجريبي تم حذفهم.", demo_delete_failed:"فشل الحذف.",
    js_error_prefix:"خطأ : ", admin_delete_prefix:"⚠️ حذف نهائي لـ ", admin_delete_suffix:" عضو(أعضاء)؟\n\n  • ", admin_delete_final:"\n\nهذا الإجراء غير قابل للتراجع.", delete_error:"خطأ أثناء الحذف.", network_error:"خطأ في الشبكة.", select_member_first:"اختر عضواً أولاً من القائمة."
  },
  en:{
    unlock_birth_title:"Enter the password to edit the birth date", photo_path_example:"Example: C:\\Users\\Admin\\Pictures\\photo.jpg",
    export_excel_title:"Download all members as an Excel file", import_excel_title:"Import members from an Excel file",
    fs_close_title:"Close (Esc)", backup_title:"Create a database backup", demo_title:"Demo",
    export_share_title:"Export my contributions to share them", import_share_title:"Import contributions from a relative", more_options:"More options",
    prophet_tree_title:"Prophet Muhammad ﷺ tree", language_title:"Language", theme_title:"Toggle light / dark",
    admin_access:"Administrator access", admin_active:"Admin active", admin_pwd_placeholder:"Admin password...", admin_pwd_incorrect:"Incorrect password.", cancel:"Cancel", confirm:"Confirm",
    backup_confirm:"Create a database backup now?",
    excel_import_confirm_prefix:"Import the file “", excel_import_confirm_suffix:"”? Existing members with the same ID will be updated.",
    demo_load_confirm:"Load the DEMO tree?\n\n⚠️ This ADDS fictional members (FOULEN family) to your database. Useful to explore the software. You can delete them afterwards.",
    demo_load_success_suffix:" demo members (FOULEN family) added.", demo_load_failed:"Loading failed.",
    demo_delete_confirm:"Delete all DEMO members (FOULEN, BENNANI, TRABELSI, JEBALI)?\n\nOnly members added via the demo button will be removed.",
    demo_delete_success_suffix:" demo member(s) deleted.", demo_delete_failed:"Deletion failed.",
    js_error_prefix:"Error: ", admin_delete_prefix:"⚠️ Permanently delete ", admin_delete_suffix:" member(s)?\n\n  • ", admin_delete_final:"\n\nThis action cannot be undone.", delete_error:"Error while deleting.", network_error:"Network error.", select_member_first:"Select a member first from the drop-down list."
  },
  es:{
    unlock_birth_title:"Introduzca la contraseña para modificar la fecha de nacimiento", photo_path_example:"Ejemplo: C:\\Users\\Admin\\Pictures\\photo.jpg",
    export_excel_title:"Descargar todos los miembros en formato Excel", import_excel_title:"Importar miembros desde un archivo Excel",
    fs_close_title:"Cerrar (Esc)", backup_title:"Crear una copia de seguridad de la base de datos", demo_title:"Demostración",
    export_share_title:"Exportar mis contribuciones para compartirlas", import_share_title:"Importar las contribuciones de un familiar", more_options:"Más opciones",
    prophet_tree_title:"Árbol del Profeta Mohamed ﷺ", language_title:"Idioma", theme_title:"Cambiar claro / oscuro",
    admin_access:"Acceso de administrador", admin_active:"Admin activo", admin_pwd_placeholder:"Contraseña de administrador...", admin_pwd_incorrect:"Contraseña incorrecta.", cancel:"Cancelar", confirm:"Confirmar",
    backup_confirm:"¿Crear ahora una copia de seguridad de la base de datos?",
    excel_import_confirm_prefix:"¿Importar el archivo « ", excel_import_confirm_suffix:" »? Se actualizarán los miembros existentes con el mismo ID.",
    demo_load_confirm:"¿Cargar el árbol de DEMOSTRACIÓN?\n\n⚠️ Esto AÑADE miembros ficticios (familia FOULEN) a su base. Es útil para descubrir el programa. Puede eliminarlos después.",
    demo_load_success_suffix:" miembros de demostración (familia FOULEN) añadidos.", demo_load_failed:"Error al cargar.",
    demo_delete_confirm:"¿Eliminar los miembros de demostración (FOULEN, BENNANI, TRABELSI, JEBALI)?\n\nSolo se eliminarán los miembros añadidos mediante el botón Demo.",
    demo_delete_success_suffix:" miembro(s) de demostración eliminado(s).", demo_delete_failed:"Error al eliminar.",
    js_error_prefix:"Error: ", admin_delete_prefix:"⚠️ ¿Eliminar definitivamente ", admin_delete_suffix:" miembro(s)?\n\n  • ", admin_delete_final:"\n\nEsta acción es irreversible.", delete_error:"Error al eliminar.", network_error:"Error de red.", select_member_first:"Seleccione primero un miembro en la lista desplegable."
  },
  tr:{
    unlock_birth_title:"Doğum tarihini değiştirmek için parolayı girin", photo_path_example:"Örnek: C:\\Users\\Admin\\Pictures\\photo.jpg",
    export_excel_title:"Tüm üyeleri Excel biçiminde indir", import_excel_title:"Excel dosyasından üye içe aktar",
    fs_close_title:"Kapat (Esc)", backup_title:"Veritabanı yedeği oluştur", demo_title:"Demo",
    export_share_title:"Katkılarımı paylaşmak için dışa aktar", import_share_title:"Bir yakının katkılarını içe aktar", more_options:"Daha fazla seçenek",
    prophet_tree_title:"Hz. Muhammed ﷺ ağacı", language_title:"Dil", theme_title:"Açık / koyu tema değiştir",
    admin_access:"Yönetici erişimi", admin_active:"Yönetici etkin", admin_pwd_placeholder:"Yönetici parolası...", admin_pwd_incorrect:"Parola yanlış.", cancel:"İptal", confirm:"Onayla",
    backup_confirm:"Veritabanı yedeği şimdi oluşturulsun mu?",
    excel_import_confirm_prefix:"« ", excel_import_confirm_suffix:" » dosyası içe aktarılsın mı? Aynı ID'ye sahip mevcut üyeler güncellenecek.",
    demo_load_confirm:"DEMO ağacı yüklensin mi?\n\n⚠️ Bu işlem veritabanınıza kurgusal üyeler (FOULEN ailesi) EKLER. Programı keşfetmek için kullanışlıdır. Daha sonra silebilirsiniz.",
    demo_load_success_suffix:" demo üyesi (FOULEN ailesi) eklendi.", demo_load_failed:"Yükleme başarısız.",
    demo_delete_confirm:"Demo üyeleri (FOULEN, BENNANI, TRABELSI, JEBALI) silinsin mi?\n\nYalnızca Demo düğmesiyle eklenen üyeler silinir.",
    demo_delete_success_suffix:" demo üyesi silindi.", demo_delete_failed:"Silme başarısız.",
    js_error_prefix:"Hata: ", admin_delete_prefix:"⚠️ Kalıcı olarak ", admin_delete_suffix:" üye silinsin mi?\n\n  • ", admin_delete_final:"\n\nBu işlem geri alınamaz.", delete_error:"Silme sırasında hata.", network_error:"Ağ hatası.", select_member_first:"Önce açılır listeden bir üye seçin."
  }
};
function tr(key){
  var lang = document.documentElement.getAttribute('lang') || 'fr';
  var dict = I18N[lang] || I18N.fr;
  var ui = UI_I18N[lang] || UI_I18N.fr;
  return (dict && dict[key]) || (ui && ui[key]) || (I18N.fr && I18N.fr[key]) || UI_I18N.fr[key] || key;
}

function applyLang(lang){
  var dict = I18N[lang] || I18N.fr;
  var isAr = lang === 'ar';
  document.documentElement.setAttribute('lang', lang);
  document.documentElement.setAttribute('dir', isAr ? 'rtl' : 'ltr');

  /* Éléments avec data-i18n */
  document.querySelectorAll('[data-i18n]').forEach(function(el){
    var key = el.getAttribute('data-i18n');
    el.textContent = tr(key);
  });
  /* Placeholders */
  document.querySelectorAll('[data-i18n-ph]').forEach(function(el){
    var key = el.getAttribute('data-i18n-ph');
    el.setAttribute('placeholder', tr(key));
  });
  /* Infobulles (tooltips) */
  document.querySelectorAll('[data-i18n-title]').forEach(function(el){
    var key = el.getAttribute('data-i18n-title');
    el.setAttribute('title', tr(key));
  });
  /* Noms bilingues */
  document.querySelectorAll('.bi-name').forEach(function(el){
    var lng = document.documentElement.getAttribute('lang') || 'fr';
    var attr = lng==='ar' ? 'data-ar' : (lng==='en' ? 'data-en' : (lng==='es' ? 'data-es' : (lng==='tr' ? 'data-tr' : 'data-fr')));
    var v = el.getAttribute(attr) || el.getAttribute('data-fr');
    if (v) el.textContent = v;
  });
  /* Boutons toolbar avec data-fr/data-ar (ex: bouton Exemple) */
  var _attr = isAr ? 'data-ar' : (lang==='en' ? 'data-en' : (lang==='es' ? 'data-es' : (lang==='tr' ? 'data-tr' : 'data-fr')));
  document.querySelectorAll('[data-fr]:not(.bi-name)').forEach(function(el){
    var v = el.getAttribute(_attr) || el.getAttribute('data-fr');
    if (v) el.textContent = v;
  });
  /* Options du filtre par nom (label arabe, valeur inchangée) — robuste */
  var NAME_AR = {
    "AYARI":"العياري","BCHIR":"بشير","BEN AMOR":"بن عمر","BEN AMAR":"بن عمر",
    "DAHANI":"دهاني","DRIDI":"الدريدي","GHEDAMSI":"الغدامسي","LARNAOUT":"الأرناؤوط",
    "TRABELSI":"الطرابلسي","ROUACHED":"رواشد","TRIAA":"تريعة","NEITRAHOU":"نايت راحو",
    "BEN AMOR ":"بن عمر"
  };
  document.querySelectorAll('select[name="nom"] option').forEach(function(el){
    var fr = el.getAttribute('data-fr') || el.value || el.textContent;
    var ar = el.getAttribute('data-ar') || NAME_AR[(fr||'').trim().toUpperCase()] || fr;
    el.textContent = isAr ? ar : fr;
  });

  /* Sélecteur de langue : refléter la langue courante */
  var ls = document.getElementById('lang-select');
  if (ls) ls.value = lang;
  var lb = document.getElementById('lang-btn');
  if (lb) {
    var langs = ['fr','ar','en','es','tr'];
    var labels = {fr:'FR', ar:'ع', en:'EN', es:'ES', tr:'TR'};
    var i = langs.indexOf(lang);
    var nxt = langs[(i + 1) % langs.length];
    lb.textContent = labels[nxt];
    lb.title = tr('language_title');
  }

  /* Contenu modale aide (data-i18n sur les éléments internes) */
  document.querySelectorAll('#help-modal [data-i18n]').forEach(function(el){
    var key = el.getAttribute('data-i18n');
    el.textContent = tr(key);
  });

  /* Summaries aide : data-i18n-summary → ne remplace que le texte, garde l'émoji */
  document.querySelectorAll('#help-modal-body summary[data-i18n-summary]').forEach(function(el){
    var key = el.getAttribute('data-i18n-summary');
    if (!dict[key]) return;
    // Extraire l'émoji (1er char non-espace) et remplacer le reste
    var full = el.textContent.trim();
    var emojiMatch = full.match(/^([^\\w\\u0600-\\u06FF\\u00C0-\\u024F\\s][\\/\\s]*)+/);
    var prefix = emojiMatch ? emojiMatch[1].trimEnd() : '';
    el.textContent = prefix + '  ' + dict[key];
  });

  /* Bouton fermer de la modale aide */
  var hcBtn = document.querySelector('#help-modal-header .help-close-btn');
  if (hcBtn) hcBtn.innerHTML = '✕ <span>' + tr('fs_close') + '</span>';

  /* Sous-titre header */
  var hv = document.querySelector('.header-version');
  if (hv) {
    var verMatch = hv.textContent.match(/V?[\\d.]+/i);
    var ver = verMatch ? verMatch[0] : '';
    hv.textContent = tr('tree_subtitle') + ' · MNG e-Familia ' + ver + ' — © 2026';
  }

  /* Overlay plein écran */
  var fsTitle = document.getElementById('fs-title');
  if (fsTitle) {
    var badge = document.getElementById('fs-scope-badge');
    var badgeHtml = badge ? badge.outerHTML : '';
    fsTitle.innerHTML = tr('fs_title') + badgeHtml;
  }
  var fsBtns = document.querySelectorAll('#fs-toolbar button');
  if (fsBtns.length >= 5) {
    fsBtns[0].title = tr('fs_reduce');
    fsBtns[1].title = tr('fs_enlarge');
    fsBtns[2].textContent = tr('fs_normal');
    fsBtns[2].title = tr('fs_normal');
    fsBtns[3].textContent = tr('fs_print');
    fsBtns[4].innerHTML = '✕ ' + tr('fs_close');
    fsBtns[4].title = tr('fs_close_title');
  }

  /* Compteur de résultats */
  var counter = document.getElementById('result-count');
  if (counter && isAr) {
    var n = parseInt(counter.textContent) || 0;
    counter.textContent = n + ' ' + (n <= 1 ? 'نتيجة' : 'نتائج');
  }

  /* Sélect état civil : remapper les valeurs affichées */
  var _cm = {
    'Célibataire': {ar:'أعزب/عزباء', en:'Single',    es:'Soltero/a',  tr:'Bekâr'},
    'Marié':       {ar:'متزوج',       en:'Married',   es:'Casado',     tr:'Evli'},
    'Mariée':      {ar:'متزوجة',      en:'Married',   es:'Casada',     tr:'Evli'},
    'Divorcé':     {ar:'مطلق',        en:'Divorced',  es:'Divorciado', tr:'Boşanmış'},
    'Divorcée':    {ar:'مطلقة',       en:'Divorced',  es:'Divorciada', tr:'Boşanmış'},
    'Veuf':        {ar:'أرمل',        en:'Widower',   es:'Viudo',      tr:'Dul'},
    'Veuve':       {ar:'أرملة',       en:'Widow',     es:'Viuda',      tr:'Dul'},
    'Séparé':      {ar:'منفصل',       en:'Separated', es:'Separado',   tr:'Ayrı'},
    'Séparée':     {ar:'منفصلة',      en:'Separated', es:'Separada',   tr:'Ayrı'},
    'Décédé':      {ar:'متوفى',       en:'Deceased',  es:'Fallecido',  tr:'Vefat etmiş'},
    'Décédée':     {ar:'متوفاة',      en:'Deceased',  es:'Fallecida',  tr:'Vefat etmiş'},
  };
  var _autoLabel = {fr:'— automatique —',ar:'— تلقائي —',en:'— automatic —',es:'— automático —',tr:'— otomatik —'};
  document.querySelectorAll('select[name="etat_civil"] option').forEach(function(opt){
    if (!opt.value) {
      opt.textContent = _autoLabel[lang] || '— automatique —';
    } else if (_cm[opt.value]) {
      opt.textContent = (lang==='fr') ? opt.value : (_cm[opt.value][lang] || opt.value);
    }
  });

  /* Labels d'aide (field-help, filter-help) avec data-i18n-help */
  document.querySelectorAll('[data-i18n-help]').forEach(function(el){
    var key = el.getAttribute('data-i18n-help');
    el.textContent = tr(key);
  });

  /* Options Sexe */
  document.querySelectorAll('[data-i18n-opt]').forEach(function(el){
    var key = el.getAttribute('data-i18n-opt');
    el.textContent = tr(key);
  });

  /* Labels "Mariage avec X" */
  document.querySelectorAll('.marriage-with-label').forEach(function(el){
    el.textContent = isAr ? 'زواج مع' : 'Mariage avec';
  });

  /* Civil status badge value (affiche "Marié", "Veuf", etc.) */
  var csBadge = document.querySelector('.civil-status-badge');
  if (csBadge && isAr) {
    var strong = csBadge.querySelector('strong');
    if (strong) strong.textContent = dict['civil_status'] || 'الحالة المدنية';
  }

  /* Séparateur ":" après "Filtre actuel" */
  document.querySelectorAll('.filter-sep').forEach(function(el){
    el.textContent = isAr ? ' : ' : ' : ';
  });

  /* Badge décédés dans le h2 : "† N décédé(s)" */
  document.querySelectorAll('[data-i18n-deceased-nb]').forEach(function(el){
    var nb = parseInt(el.getAttribute('data-i18n-deceased-nb')) || 0;
    var lng = document.documentElement.getAttribute('lang') || 'fr';
    el.textContent = lng==='ar'
      ? ('† ' + nb + ' متوف' + (nb > 1 ? 'ون' : ''))
      : (lng==='en'
         ? ('† ' + nb + ' deceased')
         : ('† ' + nb + ' décédé' + (nb > 1 ? 's' : '')));
  });

  /* Bouton toggle décédés : "† Décédés (N)" */
  document.querySelectorAll('[data-i18n-deceased-count]').forEach(function(el){
    var nb = el.getAttribute('data-i18n-deceased-count');
    var lng = document.documentElement.getAttribute('lang') || 'fr';
    el.textContent = lng==='ar' ? ('† المتوفون (' + nb + ')')
                   : (lng==='en' ? ('† Deceased (' + nb + ')')
                   : (lng==='es' ? ('† Fallecidos (' + nb + ')')
                   : (lng==='tr' ? ('† Vefat edenler (' + nb + ')')
                   : ('† Décédés (' + nb + ')'))));
  });

  /* current-tree-mode badge */
  var modeEl = document.querySelector('.current-tree-mode');
  if (modeEl) {
    var scope = modeEl.getAttribute('data-scope') || 'all';
    var withSp = modeEl.getAttribute('data-spouses') === '1';
    var lng = document.documentElement.getAttribute('lang') || 'fr';
    var scopeMap = {
      all:         lng==='ar' ? 'الشجرة الكاملة' : (lng==='en' ? 'Full tree'     : (lng==='es' ? 'Árbol completo'      : (lng==='tr' ? 'Tüm ağaç'           : 'Arbre complet'))),
      ancestors:   lng==='ar' ? 'الأجداد'         : (lng==='en' ? 'Ancestors'     : (lng==='es' ? 'Ascendientes'        : (lng==='tr' ? 'Atalar'             : 'Ascendants'))),
      descendants: lng==='ar' ? 'الأحفاد'         : (lng==='en' ? 'Descendants'   : (lng==='es' ? 'Descendientes'       : (lng==='tr' ? 'Soyundan gelenler'  : 'Descendants'))),
      both:        lng==='ar' ? 'أجداد + أحفاد'   : (lng==='en' ? 'Anc. + Desc.'  : (lng==='es' ? 'Asc. + Desc.'        : (lng==='tr' ? 'Ata + Soy'          : 'Asc. + Desc.'))),
      siblings:    lng==='ar' ? 'الإخوة والأخوات' : (lng==='en' ? 'Siblings'      : (lng==='es' ? 'Hermanos'            : (lng==='tr' ? 'Kardeşler'          : 'Frères et sœurs'))),
      connected:   lng==='ar' ? 'شجرة العضو كاملة' : (lng==='en' ? "Member's full tree" : (lng==='es' ? 'Árbol completo del miembro' : (lng==='tr' ? 'Üyenin tüm ağacı'   : 'Arbre entier du membre'))),
    };
    var spousesTxt = withSp
      ? (lng==='ar' ? 'مع الأزواج' : (lng==='en' ? 'with spouses'    : (lng==='es' ? 'con cónyuges' : (lng==='tr' ? 'eşlerle'    : 'avec conjoints'))))
      : (lng==='ar' ? 'بدون أزواج' : (lng==='en' ? 'without spouses' : (lng==='es' ? 'sin cónyuges' : (lng==='tr' ? 'eşsiz'      : 'sans conjoints'))));
    /* Conserver le nom du membre focus si présent (après " — ") */
    var existing = modeEl.textContent;
    var focusPart = '';
    var dashIdx = existing.indexOf(' — ');
    if (dashIdx !== -1) {
      var afterDash = existing.slice(dashIdx + 3);
      /* Si c'est "avec/sans conjoints" ou traduction, ne pas conserver */
      var spouseWords = ['avec conjoints','sans conjoints','مع الأزواج','بدون أزواج','with spouses','without spouses','con cónyuges','sin cónyuges','eşlerle','eşsiz'];
      var isSpouseWord = spouseWords.some(function(w){ return afterDash.trim() === w; });
      if (!isSpouseWord) {
        var secondDash = afterDash.indexOf(' — ');
        var memberName = secondDash !== -1 ? afterDash.slice(0, secondDash) : afterDash;
        focusPart = ' — ' + memberName.trim();
      }
    }
    modeEl.textContent = (scopeMap[scope] || scopeMap['all']) + focusPart + ' — ' + spousesTxt;
  }

  /* Texte "Enfants avec X" dans l'arbre */
  document.querySelectorAll('.children-group-label').forEach(function(el){
    var allPrefixes = ['Enfants avec','Children with','أبناء مع','Hijos con','Şu eşten çocuklar:'];
    var newPrefix = (I18N[lng] && I18N[lng].children_with) || 'Enfants avec';
    var text = el.textContent;
    for (var i = 0; i < allPrefixes.length; i++) {
      var p = allPrefixes[i];
      if (text.indexOf(p) === 0) {
        text = newPrefix + text.slice(p.length);
        break;
      }
    }
    el.textContent = text;
  });

  /* Option par défaut du sélecteur focus arbre */
  var focusSel = document.getElementById('tree-focus-selector');
  if (focusSel && focusSel.options.length > 0 && !focusSel.options[0].value) {
    var lngF = document.documentElement.getAttribute('lang') || 'fr';
    focusSel.options[0].textContent = lngF==='ar' ? 'اختر عضواً للتركيز...' : (lngF==='en' ? 'Select a member...' : (lngF==='es' ? 'Seleccionar un miembro...' : (lngF==='tr' ? 'Bir üye seçin...' : 'Sélectionner un membre...')));
  }

  /* Option par défaut du sélecteur rapide */
  var memberSel = document.getElementById('member-selector');
  if (memberSel && memberSel.options.length > 0 && !memberSel.options[0].value) {
    var lngM = document.documentElement.getAttribute('lang') || 'fr';
    memberSel.options[0].textContent = lngM==='ar' ? 'اختر عضواً...' : (lngM==='en' ? 'Select a member...' : (lngM==='es' ? 'Seleccionar un miembro...' : (lngM==='tr' ? 'Bir üye seçin...' : 'Sélectionner un membre...')));
  }

  /* Options génériques avec data-i18n */
  document.querySelectorAll('option[data-i18n]').forEach(function(opt){
    var key = opt.getAttribute('data-i18n');
    if (dict[key]) opt.textContent = dict[key];
  });

  /* Options membres bilingues : data-fr / data-ar / data-en */
  document.querySelectorAll('option[data-fr][data-ar]').forEach(function(opt){
    var lngO = document.documentElement.getAttribute('lang') || 'fr';
    var a = lngO==='ar' ? opt.getAttribute('data-ar')
          : (lngO==='en' ? (opt.getAttribute('data-en') || opt.getAttribute('data-fr'))
          : opt.getAttribute('data-fr'));
    opt.textContent = a;
  });
}
function toggleLang(){
  // Cycle entre les langues disponibles
  var langs = ['fr','ar','en','es','tr'];
  var cur = document.documentElement.getAttribute('lang') || 'fr';
  var i = langs.indexOf(cur);
  var next = langs[(i + 1) % langs.length];
  try { localStorage.setItem('mng_lang', next); } catch(e){}
  applyLang(next);
}
function setLang(lang){
  if(!lang) return;
  try { localStorage.setItem('mng_lang', lang); } catch(e){}
  applyLang(lang);
}
(function(){
  var saved = 'fr';
  try { saved = localStorage.getItem('mng_lang') || 'fr'; } catch(e){}
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', function(){ applyLang(saved); });
  } else {
    applyLang(saved);
  }
})();


/* ── Nationalités : widget multi-valeur ── */
function _natSync() {
  var container = document.getElementById('nat-container');
  var hidden = document.getElementById('nat-hidden');
  if (!container || !hidden) return;
  var tags = container.querySelectorAll('.nat-tag');
  var vals = [];
  tags.forEach(function(t){ var v = t.getAttribute('data-val'); if(v) vals.push(v); });
  hidden.value = vals.join(',');
}
function removeNat(btn) {
  var tag = btn.closest('.nat-tag');
  if (tag) { tag.remove(); _natSync(); }
}
/* Liste des nationalités par langue (injectée par le serveur). */
var NAT_LABELS = NAT_LABELS_PLACEHOLDER;

function _natAddTag(val) {
  val = (val || '').trim();
  if (!val) return;
  var container = document.getElementById('nat-container');
  if (!container) return;
  var existing = container.querySelectorAll('.nat-tag');
  for (var i=0; i<existing.length; i++) {
    if (existing[i].getAttribute('data-val') === val) return; // doublon
  }
  var span = document.createElement('span');
  span.className = 'nat-tag';
  span.setAttribute('data-val', val);
  span.style.cssText = 'display:inline-flex;align-items:center;gap:4px;padding:3px 8px;background:var(--blue-50,#eff6ff);border:1px solid var(--blue-200,#bfdbfe);border-radius:12px;font-size:12px;';
  span.innerHTML = val + '<button type="button" onclick="removeNat(this)" style="border:0;background:transparent;cursor:pointer;color:#6b7280;font-size:14px;line-height:1;padding:0 2px;">×</button>';
  var addBtn = container.querySelector('button[onclick="addNationalite()"]');
  container.insertBefore(span, addBtn);
  _natSync();
}

function addNationalite() {
  var lang = document.documentElement.getAttribute('lang') || 'fr';
  var isAr = lang === 'ar';
  var label  = {fr:'Nationalité', ar:'الجنسية', en:'Nationality', es:'Nacionalidad', tr:'Uyruk'}[lang] || 'Nationalité';
  var addLbl = {fr:'Ajouter', ar:'إضافة', en:'Add', es:'Agregar', tr:'Ekle'}[lang] || 'Ajouter';
  var cancelLbl = {fr:'Annuler', ar:'إلغاء', en:'Cancel', es:'Cancelar', tr:'İptal'}[lang] || 'Annuler';
  var ph = {fr:'Choisir ou saisir…', ar:'اختر أو اكتب…', en:'Choose or type…', es:'Elegir o escribir…', tr:'Seçin veya yazın…'}[lang] || 'Choisir ou saisir…';

  // Options dans la langue courante (repli FR), dédoublonnées et triées.
  var opts = (NAT_LABELS && NAT_LABELS[lang]) ? NAT_LABELS[lang] : (NAT_LABELS ? NAT_LABELS.fr : []);

  // Construire la modale.
  var ov = document.createElement('div');
  ov.className = 'del-overlay show';
  ov.style.cssText = 'position:fixed;inset:0;background:rgba(15,23,42,.45);display:flex;align-items:center;justify-content:center;z-index:9999;';
  var optsHtml = '';
  for (var i=0; i<opts.length; i++) {
    var o = String(opts[i]).replace(/"/g,'&quot;');
    optsHtml += '<option value="' + o + '"></option>';
  }
  ov.innerHTML =
    '<div role="dialog" aria-modal="true" dir="' + (isAr?'rtl':'ltr') + '" style="background:#fff;border-radius:14px;padding:22px;max-width:340px;width:90%;box-shadow:0 12px 40px rgba(15,23,42,.25);">'
    + '<div style="font-size:15px;font-weight:700;color:#1e3a5f;margin-bottom:12px;">🌍 ' + label + '</div>'
    + '<input id="nat-input-modal" list="nat-datalist-modal" placeholder="' + ph + '" autocomplete="off" '
    + 'style="width:100%;padding:9px 11px;border:1px solid #cbd5e1;border-radius:9px;font-size:14px;box-sizing:border-box;' + (isAr?'text-align:right;':'') + '">'
    + '<datalist id="nat-datalist-modal">' + optsHtml + '</datalist>'
    + '<div style="display:flex;gap:8px;justify-content:flex-end;margin-top:16px;">'
    + '<button type="button" id="nat-cancel-modal" style="padding:8px 14px;border:1px solid #cbd5e1;background:#f1f5f9;border-radius:8px;cursor:pointer;font-size:13px;">' + cancelLbl + '</button>'
    + '<button type="button" id="nat-ok-modal" style="padding:8px 14px;border:0;background:#2563eb;color:#fff;border-radius:8px;cursor:pointer;font-size:13px;font-weight:600;">' + addLbl + '</button>'
    + '</div></div>';
  document.body.appendChild(ov);

  var input = document.getElementById('nat-input-modal');
  if (input) input.focus();

  function close() { if (ov && ov.parentNode) ov.parentNode.removeChild(ov); }
  function confirm() {
    var v = input ? input.value.trim() : '';
    if (v) _natAddTag(v);
    close();
  }
  ov.addEventListener('click', function(e){ if (e.target === ov) close(); });
  document.getElementById('nat-cancel-modal').addEventListener('click', close);
  document.getElementById('nat-ok-modal').addEventListener('click', confirm);
  if (input) input.addEventListener('keydown', function(e){
    if (e.key === 'Enter') { e.preventDefault(); confirm(); }
    else if (e.key === 'Escape') { close(); }
  });
}

/* Proposer une translittération arabe (modifiable) pour les champs du formulaire */
function proposeArabic(){
  var form = document.querySelector('form[action^="/update/"], form[action^="/add"]');
  if (!form) return;
  function val(n){ var e=form.querySelector('[name="'+n+'"]'); return e?e.value:''; }
  function setIfEmpty(n,v){ var e=form.querySelector('[name="'+n+'"]'); if(e && !e.value.trim() && v) e.value=v; }
  var q = new URLSearchParams();
  q.set('prenom', val('prenom'));
  q.set('nom', val('nom'));
  q.set('profession', val('profession'));
  q.set('notes', val('notes'));
  q.set('ville', val('ville'));
  q.set('pays', val('pays'));
  q.set('nationalites', val('nationalites'));   // depuis le champ caché du widget
  fetch('/translit?' + q.toString())
    .then(function(r){ return r.json(); })
    .then(function(d){
      setIfEmpty('prenom_ar', d.prenom_ar);
      setIfEmpty('nom_ar', d.nom_ar);
      setIfEmpty('profession_ar', d.profession_ar);
      setIfEmpty('notes_ar', d.notes_ar);
      setIfEmpty('ville_ar', d.ville_ar);
      setIfEmpty('pays_ar', d.pays_ar);
      // Nationalités : remplacer les tags par leur forme arabe.
      _natReplaceAll(d.nationalites_ar);
    })
    .catch(function(e){ console.error('translit', e); });
}

/* Proposer une translittération française (modifiable) depuis les champs arabes */
function proposeFrench(){
  var form = document.querySelector('form[action^="/update/"], form[action^="/add"]');
  if (!form) return;
  function val(n){ var e=form.querySelector('[name="'+n+'"]'); return e?e.value:''; }
  function setIfEmpty(n,v){ var e=form.querySelector('[name="'+n+'"]'); if(e && !e.value.trim() && v) e.value=v; }
  function setSelectIfEmpty(n,v){
    var e=form.querySelector('[name="'+n+'"]');
    if(e && e.tagName==='SELECT' && !e.value && v){
      for(var i=0;i<e.options.length;i++){ if(e.options[i].value===v){ e.selectedIndex=i; break; } }
    }
  }
  var q = new URLSearchParams();
  q.set('prenom_ar', val('prenom_ar'));
  q.set('nom_ar', val('nom_ar'));
  q.set('profession_ar', val('profession_ar'));
  q.set('notes_ar', val('notes_ar'));
  q.set('ville_ar', val('ville_ar'));
  q.set('pays_ar', val('pays_ar'));
  q.set('nationalites', val('nationalites'));   // formes actuelles (souvent arabes)
  fetch('/translit-fr?' + q.toString())
    .then(function(r){ return r.json(); })
    .then(function(d){
      setIfEmpty('prenom', d.prenom);
      setIfEmpty('nom', d.nom);
      setIfEmpty('profession', d.profession);
      setIfEmpty('notes', d.notes);
      setIfEmpty('ville', d.ville);
      setSelectIfEmpty('pays', d.pays);         // « pays » est une liste déroulante
      // Nationalités : remplacer les tags par leur forme française.
      _natReplaceAll(d.nationalites_fr);
    })
    .catch(function(e){ console.error('translit-fr', e); });
}

/* Remplace tous les tags de nationalité par la liste fournie (CSV). */
function _natReplaceAll(csv){
  var container = document.getElementById('nat-container');
  if (!container || csv === undefined || csv === null) return;
  var newVals = String(csv).split(',').map(function(s){ return s.trim(); }).filter(Boolean);
  if (!newVals.length) return;
  // Retirer les tags existants (conserver le bouton + Ajouter).
  container.querySelectorAll('.nat-tag').forEach(function(t){ t.remove(); });
  newVals.forEach(function(v){ _natAddTag(v); });
}

/* ── Création rapide d'un nouveau membre comme conjoint ── */
function openQuickSpouse(){
  var lang = document.documentElement.getAttribute('lang') || 'fr';
  var isAr = lang === 'ar';
  var L = {
    fr:{title:'Nouveau membre (conjoint)', fn:'Prénom', ln:'Nom', fnAr:'Prénom (arabe)', lnAr:'Nom (arabe)',
        sex:'Sexe', male:'Homme', female:'Femme', none:'—', cancel:'Annuler', create:'Créer et ajouter',
        need:'Veuillez saisir au moins un prénom ou un nom.', err:'Erreur lors de la création.'},
    ar:{title:'عضو جديد (زوج/ة)', fn:'الاسم', ln:'اللقب', fnAr:'الاسم (عربي)', lnAr:'اللقب (عربي)',
        sex:'الجنس', male:'ذكر', female:'أنثى', none:'—', cancel:'إلغاء', create:'إنشاء وإضافة',
        need:'يرجى إدخال الاسم أو اللقب على الأقل.', err:'خطأ أثناء الإنشاء.'},
    en:{title:'New member (spouse)', fn:'First name', ln:'Last name', fnAr:'First name (Arabic)', lnAr:'Last name (Arabic)',
        sex:'Sex', male:'Male', female:'Female', none:'—', cancel:'Cancel', create:'Create and add',
        need:'Please enter at least a first or last name.', err:'Error while creating.'},
    es:{title:'Nuevo miembro (cónyuge)', fn:'Nombre', ln:'Apellido', fnAr:'Nombre (árabe)', lnAr:'Apellido (árabe)',
        sex:'Sexo', male:'Hombre', female:'Mujer', none:'—', cancel:'Cancelar', create:'Crear y añadir',
        need:'Introduzca al menos un nombre o apellido.', err:'Error al crear.'},
    tr:{title:'Yeni üye (eş)', fn:'Ad', ln:'Soyad', fnAr:'Ad (Arapça)', lnAr:'Soyad (Arapça)',
        sex:'Cinsiyet', male:'Erkek', female:'Kadın', none:'—', cancel:'İptal', create:'Oluştur ve ekle',
        need:'Lütfen en az bir ad veya soyad girin.', err:'Oluşturma hatası.'}
  };
  var t = L[lang] || L.fr;

  var ov = document.createElement('div');
  ov.className = 'qs-overlay';
  ov.innerHTML =
    '<div class="qs-modal" role="dialog" aria-modal="true" dir="' + (isAr?'rtl':'ltr') + '">'
    + '<h3>👤 ' + t.title + '</h3>'
    + '<div class="qs-row">'
    +   '<div><label>' + t.fn + '</label><input id="qs-prenom" autocomplete="off"></div>'
    +   '<div><label>' + t.ln + '</label><input id="qs-nom" autocomplete="off"></div>'
    + '</div>'
    + '<div class="qs-row">'
    +   '<div><label>' + t.fnAr + '</label><input id="qs-prenom-ar" dir="rtl" autocomplete="off"></div>'
    +   '<div><label>' + t.lnAr + '</label><input id="qs-nom-ar" dir="rtl" autocomplete="off"></div>'
    + '</div>'
    + '<label>' + t.sex + '</label>'
    + '<select id="qs-sexe">'
    +   '<option value="">' + t.none + '</option>'
    +   '<option value="Homme">' + t.male + '</option>'
    +   '<option value="Femme">' + t.female + '</option>'
    + '</select>'
    + '<div class="qs-err" id="qs-err"></div>'
    + '<div class="qs-actions">'
    +   '<button type="button" class="qs-cancel" id="qs-cancel">' + t.cancel + '</button>'
    +   '<button type="button" class="qs-ok" id="qs-ok">' + t.create + '</button>'
    + '</div>'
    + '</div>';
  document.body.appendChild(ov);

  var pIn = document.getElementById('qs-prenom');
  if (pIn) pIn.focus();

  function close(){ if (ov && ov.parentNode) ov.parentNode.removeChild(ov); }
  ov.addEventListener('click', function(e){ if (e.target === ov) close(); });
  document.getElementById('qs-cancel').addEventListener('click', close);

  var okBtn = document.getElementById('qs-ok');
  okBtn.addEventListener('click', function(){
    var errEl = document.getElementById('qs-err');
    errEl.textContent = '';
    var body = {
      prenom: document.getElementById('qs-prenom').value.trim(),
      nom: document.getElementById('qs-nom').value.trim(),
      prenom_ar: document.getElementById('qs-prenom-ar').value.trim(),
      nom_ar: document.getElementById('qs-nom-ar').value.trim(),
      sexe: document.getElementById('qs-sexe').value
    };
    if (!body.prenom && !body.nom){ errEl.textContent = t.need; return; }
    okBtn.disabled = true;
    fetch('/add-quick-spouse', {
      method:'POST', headers:{'Content-Type':'application/json'},
      body: JSON.stringify(body)
    }).then(function(r){ return r.json(); })
      .then(function(d){
        if (!d || !d.ok){ errEl.textContent = (d && d.error) ? d.error : t.err; okBtn.disabled = false; return; }
        var sel = document.querySelector('.spouses-select');
        if (sel){
          var opt = document.createElement('option');
          opt.className = 'spouse-option';
          opt.value = d.id;
          opt.setAttribute('data-fr', d.name_fr + ' — ID ' + d.id);
          opt.setAttribute('data-ar', d.name_ar + ' — ID ' + d.id);
          var curLang = document.documentElement.getAttribute('lang') || 'fr';
          opt.textContent = (curLang === 'ar' ? d.name_ar : d.name_fr) + ' — ID ' + d.id;
          opt.selected = true;            // sélectionner automatiquement le nouveau conjoint
          sel.appendChild(opt);
          // Rafraîchir les dates de mariage si la fonction existe.
          if (typeof refreshMarriageDates === 'function'){ try { refreshMarriageDates(); } catch(e){} }
        }
        close();
      })
      .catch(function(e){ console.error('quick-spouse', e); errEl.textContent = t.err; okBtn.disabled = false; });
  });

  // Entrée = valider, Échap = fermer
  ov.addEventListener('keydown', function(e){
    if (e.key === 'Enter'){ e.preventDefault(); okBtn.click(); }
    else if (e.key === 'Escape'){ close(); }
  });
}

/* Boîte de confirmation de suppression stylée (dans la page) */
function askDeleteMember(id){
  var ov = document.getElementById('del-overlay');
  if(!ov){
    ov = document.createElement('div');
    ov.id = 'del-overlay';
    ov.className = 'del-overlay';
    var isAr = document.documentElement.getAttribute('lang') === 'ar';
    ov.innerHTML =
      '<div class="del-modal" role="dialog" aria-modal="true">'
      + '<div class="del-ic">🗑</div>'
      + '<div class="del-title" data-del-title>' + (isAr ? 'حذف هذا العضو؟' : 'Supprimer ce membre ?') + '</div>'
      + '<div class="del-text" data-del-text>' + (isAr ? 'لا يمكن التراجع عن هذا الإجراء.' : 'Cette action est irréversible.') + '</div>'
      + '<div class="del-actions">'
      + '<button type="button" class="del-cancel" onclick="closeDeleteMember()">' + (isAr ? 'إلغاء' : 'Annuler') + '</button>'
      + '<a class="del-confirm" id="del-confirm-link" href="#">' + (isAr ? 'حذف' : 'Supprimer') + '</a>'
      + '</div></div>';
    document.body.appendChild(ov);
    ov.addEventListener('click', function(e){ if(e.target===ov) closeDeleteMember(); });
  }
  document.getElementById('del-confirm-link').setAttribute('href', '/delete/' + id);
  ov.classList.add('show');
}
function closeDeleteMember(){
  var ov = document.getElementById('del-overlay');
  if(ov) ov.classList.remove('show');
}

function selectMemberForEdit(memberId) {
  var btnMod = document.getElementById('btn-modifier');
  var btnDel = document.getElementById('btn-supprimer');
  if (btnMod) btnMod.disabled = !memberId;
  if (btnDel) btnDel.disabled = !memberId;
  if (!memberId) return;
  // Charger directement le formulaire de modification du membre choisi,
  // en conservant le filtre par nom et le mode d'affichage courants.
  const p = new URLSearchParams(window.location.search);
  const qs = [];
  (p.getAll('nom') || []).forEach(n => qs.push('nom=' + encodeURIComponent(n)));
  const view = p.get('view'); if (view) qs.push('view=' + encodeURIComponent(view));
  window.location.href = '/edit-form/' + memberId;
}
function goEditMember(memberId) {
  if (!memberId) {
    alert(tr('select_member_first'));
    return;
  }
  window.location.href = '/edit-form/' + memberId;
}
function goNewMember(e) {
  if (e) e.preventDefault();
  window.location.href = '/add-form';
}
function selectTreeFocusMember(memberId) {
  const p = new URLSearchParams(window.location.search);
  p.set('view','html');
  p.delete('nom');               // focus et filtre par nom sont exclusifs
  if (memberId) {
    // Filtrer l'arbre sur la famille du membre choisi (ascendants + descendants)
    p.set('focus', memberId);
    // Garder le scope courant si déjà filtré, sinon passer en 'both'
    if (!p.get('scope') || p.get('scope') === 'all') {
      p.set('scope','both');
    }
  } else {
    p.delete('focus');
    p.set('scope','all');
  }
  window.location.href = '/?' + p.toString();
}
/* Boutons Ascendants / Descendants / Asc.+Desc. sans membre déjà ciblé :
   on applique le scope au membre choisi dans le sélecteur. */
function applyTreeScope(e, scope) {
  if (e) e.preventDefault();
  const sel = document.getElementById('tree-focus-selector');
  const fid = sel ? sel.value : '';
  const p = new URLSearchParams(window.location.search);
  p.set('view','html');
  p.delete('nom');               // focus et filtre par nom sont exclusifs
  if (!fid) {
    // Aucun membre sélectionné : on met en surbrillance le sélecteur
    // et on navigue en scope "all" sans bloquer l'interface.
    if (sel) {
      sel.style.outline = '2px solid #f59e0b';
      sel.style.boxShadow = '0 0 0 3px rgba(245,158,11,.35)';
      setTimeout(() => { sel.style.outline = ''; sel.style.boxShadow = ''; }, 1800);
      sel.focus();
    }
    // Naviguer quand même en "all" pour ne pas rester bloqué
    p.set('scope', 'all');
    p.delete('focus');
  } else {
    p.set('focus', fid);
    p.set('scope', scope);
  }
  window.location.href = '/?' + p.toString();
  return false;
}
function applyGraphZoom() {
  // Graphviz SVG
  const gv = document.getElementById('graphviz-content');
  if (gv) {
    gv.style.transform = graphZoom === 1 ? '' : 'scale(' + graphZoom + ')';
    gv.style.transformOrigin = 'top left';
  }
  // Main page tree
  const mainUl = document.querySelector('#tree-print-area .tree > ul');
  if (mainUl) {
    mainUl.style.transform = graphZoom === 1 ? '' : 'scale(' + graphZoom + ')';
    mainUl.style.transformOrigin = 'top center';
  }
  // Fullscreen: scale with corrected logical size so container scrolls properly
  const fsUl = document.querySelector('#fs-tree-container .tree > ul');
  if (fsUl) {
    if (graphZoom === 1) {
      fsUl.style.transform = '';
      fsUl.style.transformOrigin = '';
      fsUl.style.width = '';
      fsUl.style.height = '';
    } else {
      const origW = fsUl.scrollWidth;
      const origH = fsUl.scrollHeight;
      fsUl.style.transformOrigin = 'top left';
      fsUl.style.transform = 'scale(' + graphZoom + ')';
      fsUl.style.width  = (origW * graphZoom) + 'px';
      fsUl.style.height = (origH * graphZoom) + 'px';
    }
  }
}
function zoomGraph(factor) {
  graphZoom = Math.max(0.2, Math.min(5, graphZoom * factor));
  applyGraphZoom();
}
function resetGraphZoom() {
  graphZoom = 1; applyGraphZoom();
}

// ── Bouton Licence : affiche les infos de la licence installée ──
async function showLicenceInfo() {
  var lng = document.documentElement.getAttribute('lang') || 'fr';
  var L = {
    fr:{none:'Aucune licence active sur ce PC.', licence:'Licence : ', type:'Type : liée à ce PC', expires:'Expire le : ', left:'Jours restants : ', expired:'EXPIRÉE depuis ', days:' jour(s)', read:'Impossible de lire la licence : '},
    ar:{none:'لا يوجد ترخيص مُفعّل على هذا الجهاز.', licence:'الترخيص : ', type:'النوع : مرتبط بهذا الجهاز', expires:'ينتهي في : ', left:'الأيام المتبقية : ', expired:'منتهٍ منذ ', days:' يوم', read:'تعذّرت قراءة الترخيص : '},
    en:{none:'No active license on this PC.', licence:'License: ', type:'Type: linked to this PC', expires:'Expires on: ', left:'Days remaining: ', expired:'EXPIRED for ', days:' day(s)', read:'Unable to read the license: '},
    es:{none:'No hay ninguna licencia activa en este PC.', licence:'Licencia: ', type:'Tipo: vinculada a este PC', expires:'Expira el: ', left:'Días restantes: ', expired:'EXPIRADA desde hace ', days:' día(s)', read:'No se pudo leer la licencia: '},
    tr:{none:'Bu bilgisayarda etkin lisans yok.', licence:'Lisans: ', type:'Tür: bu bilgisayara bağlı', expires:'Bitiş tarihi: ', left:'Kalan gün: ', expired:'Süresi dolalı ', days:' gün', read:'Lisans okunamadı: '}
  };
  var t = L[lng] || L.fr;
  try {
    const r = await fetch('/licence-info');
    const d = await r.json();
    let msg;
    if (!d.active) {
      msg = t.none;
    } else {
      msg  = t.licence + (d.client || '—') + "\n";
      msg += t.type + "\n";
      msg += t.expires + (d.expire || '—') + "\n";
      if (d.jours_restants !== null && d.jours_restants !== undefined) {
        msg += (d.jours_restants >= 0) ? (t.left + d.jours_restants) : (t.expired + (-d.jours_restants) + t.days);
      }
    }
    alert(msg);
  } catch (e) {
    alert(t.read + e);
  }
}

// ── Bouton Exemple : charge l'arbre de démonstration ──
function confirmBackup() {
  return confirm(tr('backup_confirm'));
}
function confirmExcelImport(input) {
  if (!input.files.length) return;
  if (confirm(tr('excel_import_confirm_prefix') + input.files[0].name + tr('excel_import_confirm_suffix'))) {
    document.getElementById('excel-import-form').submit();
  } else {
    input.value = '';
  }
}

// ── Bouton Exemple : charge l'arbre de démonstration ──
async function loadExample() {
  if (!confirm(tr('demo_load_confirm'))) { return; }
  try {
    const r = await fetch('/charger-exemple', { method: 'POST' });
    const d = await r.json();
    if (d.ok) {
      alert("✅ " + d.count + tr('demo_load_success_suffix'));
      location.reload();
    } else {
      alert("❌ " + (d.error || tr('demo_load_failed')));
    }
  } catch (e) {
    alert(tr('js_error_prefix') + e);
  }
}
async function deleteExample() {
  if (!confirm(tr('demo_delete_confirm'))) return;
  try {
    const r = await fetch('/supprimer-exemple', { method: 'POST' });
    const d = await r.json();
    if (d.ok) {
      alert("✅ " + d.count + tr('demo_delete_success_suffix'));
      location.reload();
    } else {
      alert("❌ " + (d.error || tr('demo_delete_failed')));
    }
  } catch (e) {
    alert(tr('js_error_prefix') + e);
  }
}
function toggleMoreMenu(e) {
  if (e) e.stopPropagation();
  var menu = document.getElementById('tb-more-menu');
  if (!menu) return;
  menu.classList.toggle('open');
}
function toggleExempleMenu(e) {
  if (e) e.stopPropagation();
  var menu = document.getElementById('tb-exemple-menu');
  if (!menu) return;
  menu.classList.toggle('open');
}
function closeExempleMenu() {
  var menu = document.getElementById('tb-exemple-menu');
  if (menu) menu.classList.remove('open');
}
document.addEventListener('click', function(e) {
  var wrap = document.getElementById('tb-more-wrap');
  if (wrap && !wrap.contains(e.target)) {
    var menu = document.getElementById('tb-more-menu');
    if (menu) menu.classList.remove('open');
  }
  var exWrap = document.getElementById('tb-exemple-wrap');
  if (exWrap && !exWrap.contains(e.target)) {
    var exMenu = document.getElementById('tb-exemple-menu');
    if (exMenu) exMenu.classList.remove('open');
  }
});
function enterFullscreen() {
  const src = document.getElementById('tree-print-area');
  const dst = document.getElementById('fs-tree-container');
  if (!src) return;

  const treeSrc = src.querySelector('.tree');
  dst.innerHTML = '';
  if (treeSrc) {
    const clone = treeSrc.cloneNode(true);
    clone.style.maxHeight = 'none';
    clone.style.overflow = 'visible';
    dst.appendChild(clone);
  } else {
    dst.appendChild(src.cloneNode(true));
  }

  const modeEl = document.querySelector('.current-tree-mode');
  const badge = document.getElementById('fs-scope-badge');
  if (modeEl && badge) {
    badge.textContent = modeEl.textContent.trim();
    badge.style.display = 'inline-block';
  }

  const ov = document.getElementById('fs-overlay');
  ov.style.display = 'flex';
  ov.style.pointerEvents = 'auto';
  ov.classList.add('fs-open');

  // Auto-fit: laisser le DOM se calculer puis ajuster le zoom
  // Double rAF pour s'assurer que le layout est stabilise
  requestAnimationFrame(() => requestAnimationFrame(() => {
    const ul = dst.querySelector('ul');
    if (!ul) return;
    // Mesurer l'arbre SANS zoom (reset d'abord)
    ul.style.transform = '';
    ul.style.width = '';
    ul.style.height = '';
    const treeW = ul.scrollWidth;
    const treeH = ul.scrollHeight;
    const availW = dst.clientWidth  - 40;
    const availH = dst.clientHeight - 40;
    if (treeW > 0 && treeH > 0 && availW > 0 && availH > 0) {
      const scaleX = availW / treeW;
      const scaleY = availH / treeH;
      graphZoom = Math.min(scaleX, scaleY, 0.99); // jamais > 100%
      applyGraphZoom();
    }
  }));
}
function exitFullscreen() {
  var ov = document.getElementById('fs-overlay');
  ov.classList.remove('fs-open');
  ov.style.display = 'none';
  ov.style.pointerEvents = 'none';
  setTimeout(function(){ document.getElementById('fs-tree-container').innerHTML = ''; }, 50);
  graphZoom = 1;
}
function openHelp() {
  var ov = document.getElementById('help-overlay');
  if (ov) { ov.classList.add('open'); }
}
function closeHelp() {
  var ov = document.getElementById('help-overlay');
  if (ov) { ov.classList.remove('open'); }
}
document.addEventListener('keydown', function(e) {
  if (e.key === 'Escape') closeHelp();
});

function fsPrint() {
  const overlay = document.getElementById('fs-overlay');
  overlay.classList.remove('fs-open');
  overlay.style.display = 'none';
  setTimeout(function(){
    window.print();
    setTimeout(function(){
      overlay.classList.add('fs-open');
      overlay.style.display = 'flex';
    }, 500);
  }, 100);
}
document.addEventListener('keydown', e => { if (e.key === 'Escape') window.exitFullscreen(); });
function updateBirthDatesVisibility() {
  document.querySelectorAll('.birth-date').forEach(el => {
    el.style.display = birthDatesVisible ? 'inline' : 'none';
  });
  document.querySelectorAll('.birth-date-control').forEach(el => {
    if (el.classList.contains('birth-date-new-member') && !document.getElementById('member-selector')?.value)
      el.style.display = 'block';
    else
      el.style.display = birthDatesVisible ? 'block' : 'none';
  });
  document.querySelectorAll('#graphviz-content text').forEach(el => {
    if (el.textContent.includes('<DATE_NAISSANCE>')) {
      el.dataset.birthDate = '1';
      el.textContent = el.textContent.replace('<DATE_NAISSANCE>','');
    }
    if (el.dataset.birthDate === '1') el.style.display = birthDatesVisible ? 'block' : 'none';
  });
}
function adminToggleBirthDates() {
  const pwd = prompt(tr('admin_pwd_prompt'));
  if (pwd !== ADMIN_PASSWORD) { alert(tr('admin_denied')); return; }
  birthDatesVisible = !birthDatesVisible;
  updateBirthDatesVisibility();
}

/* Débloque le champ date de naissance DANS le formulaire de modification */
function unlockBirthDateInForm(btn) {
  var pwd = prompt(tr('admin_pwd_prompt'));
  if (pwd !== ADMIN_PASSWORD) { alert(tr('admin_denied')); return; }
  // Afficher le champ date de naissance du formulaire
  var form = document.getElementById('member-form');
  if (form) {
    var input = form.querySelector('input[name="naissance"]');
    if (input) {
      var label = input.closest('label');
      if (label) label.style.display = 'block';
      else input.style.display = 'inline';
    }
  }
  // Cacher le bouton (déverrouillé)
  if (btn) btn.style.display = 'none';
}

window.addEventListener('DOMContentLoaded', () => {
  birthDatesVisible = false;
  updateBirthDatesVisibility();
  // Scroll l'arbre au début (haut-gauche) au chargement
  const tree = document.getElementById('family-html-tree');
  if (tree) {
    tree.scrollLeft = 0;
    tree.scrollTop = 0;
  }
  // Clic sur une carte de l'arbre → ouvrir la fiche détaillée
  document.querySelectorAll('#tree-print-area .person[data-member-id]').forEach(el => {
    el.addEventListener('click', ev => {
      ev.stopPropagation();
      const id = el.getAttribute('data-member-id');
      if (id) window.location.href = '/membre/' + id;
    });
  });
  if (typeof applyTableFilters === 'function') applyTableFilters();
  setupTopScrollbar();
});

/* Barre de défilement horizontale en haut du tableau, synchronisée */
function setupTopScrollbar(){
  const top = document.getElementById('table-scroll-top');
  const inner = document.getElementById('table-scroll-top-inner');
  const bottom = document.getElementById('table-scroll');
  const table = document.getElementById('members-table');
  if (!top || !inner || !bottom || !table) return;
  function sync(){ inner.style.width = table.scrollWidth + 'px'; }
  sync();
  let lock = false;
  top.addEventListener('scroll', () => {
    if (lock) return; lock = true;
    bottom.scrollLeft = top.scrollLeft; lock = false;
  });
  bottom.addEventListener('scroll', () => {
    if (lock) return; lock = true;
    top.scrollLeft = bottom.scrollLeft; lock = false;
  });
  window.addEventListener('resize', sync);
  // Re-sync après un éventuel reflow (polices, images)
  setTimeout(sync, 200);
}

/* ── Table sort ── */
let sortDir = {};
function sortTable(col) {
  const tbody = document.getElementById('members-tbody');
  if (!tbody) return;
  // Trie TOUTES les lignes de membres (y compris celles masquées par un filtre)
  // pour ne pas mélanger lignes visibles et cachées.
  const rows = Array.from(tbody.querySelectorAll('tr')).filter(r => r.dataset.id);
  if (rows.length === 0) return;
  const asc = !sortDir[col];
  sortDir = {};
  sortDir[col] = asc;
  // Update header arrows
  document.querySelectorAll('#members-table th').forEach((th,i) => {
    th.classList.remove('sort-asc','sort-desc');
    if (i === col) th.classList.add(asc ? 'sort-asc' : 'sort-desc');
  });
  rows.sort((a, b) => {
    const ta = a.cells[col]?.innerText.trim() || '';
    const tb = b.cells[col]?.innerText.trim() || '';
    const na = parseFloat(ta), nb = parseFloat(tb);
    if (!isNaN(na) && !isNaN(nb)) return asc ? na - nb : nb - na;
    return asc ? ta.localeCompare(tb, 'fr') : tb.localeCompare(ta, 'fr');
  });
  rows.forEach(r => tbody.appendChild(r));
  // Le tri déplace les <tr> : on resynchronise l'affichage des sélections admin.
  if (typeof updateAdminDeleteBtn === 'function') updateAdminDeleteBtn();
}

/* ── Table search + quick filters ── */
let currentTableFilter = 'all';
function setTableFilter(f, btn){
  currentTableFilter = f;
  document.querySelectorAll('.tfilter').forEach(b => b.classList.remove('is-active'));
  if (btn) btn.classList.add('is-active');
  applyTableFilters();
}
function applyTableFilters(){
  const q = (document.getElementById('table-search')?.value || '').toLowerCase();
  let shown = 0;
  document.querySelectorAll('#members-tbody tr').forEach(row => {
    if (!row.dataset.id) return; // skip "aucun membre" row
    const text = row.innerText.toLowerCase();
    const matchText = q.length === 0 || text.includes(q);
    let matchFilter = true;
    if (currentTableFilter === 'alive') matchFilter = row.dataset.dead === '0';
    else if (currentTableFilter === 'dead') matchFilter = row.dataset.dead === '1';
    else if (currentTableFilter === 'Homme') matchFilter = row.dataset.sexe === 'Homme';
    else if (currentTableFilter === 'Femme') matchFilter = row.dataset.sexe === 'Femme';
    const visible = matchText && matchFilter;
    row.classList.toggle('hidden-row', !visible);
    if (visible) shown++;
  });
  const counter = document.getElementById('result-count');
  if (counter) counter.textContent = shown + ' résultat' + (shown > 1 ? 's' : '');
}
/* compat : ancien appel */
function filterTable(query){
  const inp = document.getElementById('table-search');
  if (inp) inp.value = query;
  applyTableFilters();
}

/* ── Mode Admin : suppression multiple ── */
var _adminActive = false;

function toggleAdminMode(){
  if(!_adminActive){
    document.getElementById('admin-pwd-overlay').style.display='flex';
    setTimeout(function(){ var i=document.getElementById('admin-pwd-input'); if(i){i.value='';i.focus();} },80);
  } else {
    _adminActive = false;
    document.getElementById('btn-admin-mode').classList.remove('active');
    document.getElementById('btn-admin-mode').textContent = '🔐 Mode Admin';
    document.getElementById('admin-multi-actions').style.display = 'none';
    document.querySelectorAll('.td-check').forEach(td => td.style.display = 'none');
    document.getElementById('th-check').style.display = 'none';
    document.getElementById('members-table').classList.remove('admin-on');
    adminUncheckAll();
  }
}
function adminPwdConfirm(){
  var pwd = document.getElementById('admin-pwd-input').value;
  document.getElementById('admin-pwd-overlay').style.display='none';
  if(pwd !== ADMIN_PASSWORD){
    document.getElementById('admin-pwd-err').style.display='block';
    setTimeout(function(){ document.getElementById('admin-pwd-err').style.display='none'; },2500);
    return;
  }
  _adminActive = true;
  document.getElementById('btn-admin-mode').classList.add('active');
  document.getElementById('btn-admin-mode').textContent = '🔓 ' + tr('admin_active');
  document.getElementById('admin-multi-actions').style.display = '';
  document.querySelectorAll('.td-check').forEach(td => td.style.display = '');
  document.getElementById('th-check').style.display = '';
  document.getElementById('members-table').classList.add('admin-on');
}
/* En mode Admin : un clic n'importe où sur la ligne coche/décoche le membre. */
function adminRowToggle(e, row){
  if(!_adminActive) return;                 // hors mode admin : comportement normal
  if(e.target.closest('a')) return;         // laisser les liens (Modifier, photo, nom) fonctionner
  const cb = row.querySelector('.admin-row-check');
  if(!cb) return;
  if(e.target !== cb){                       // si on a cliqué sur la case, ne pas inverser deux fois
    cb.checked = !cb.checked;
  }
  updateAdminDeleteBtn();
}
function adminPwdCancel(){
  document.getElementById('admin-pwd-overlay').style.display='none';
}
document.addEventListener('keydown', function(e){
  if(document.getElementById('admin-pwd-overlay').style.display==='flex'){
    if(e.key==='Enter') adminPwdConfirm();
    if(e.key==='Escape') adminPwdCancel();
  }
});
function adminCheckAll(){
  document.querySelectorAll('#members-tbody tr:not(.hidden-row) .admin-row-check').forEach(cb => {
    cb.checked = true;
    cb.closest('tr').classList.add('admin-selected');
  });
  updateAdminDeleteBtn();
}
function adminUncheckAll(){
  document.querySelectorAll('.admin-row-check').forEach(cb => {
    cb.checked = false;
    cb.closest('tr').classList.remove('admin-selected');
  });
  updateAdminDeleteBtn();
}
function updateAdminDeleteBtn(){
  const checked = document.querySelectorAll('.admin-row-check:checked');
  const btn = document.getElementById('btn-admin-delete');
  const ctr = document.getElementById('admin-sel-count');
  if(ctr) ctr.textContent = checked.length;
  if(btn) btn.disabled = checked.length === 0;
  checked.forEach(cb => cb.closest('tr').classList.add('admin-selected'));
  document.querySelectorAll('.admin-row-check:not(:checked)').forEach(cb => cb.closest('tr').classList.remove('admin-selected'));
}
function adminDeleteSelected(){
  const checked = Array.from(document.querySelectorAll('.admin-row-check:checked'));
  if(checked.length === 0) return;
  const names = checked.map(cb => cb.closest('tr').querySelector('.name-link')?.innerText || 'ID '+cb.value).join('\\n  • ');
  const ok = confirm(tr('admin_delete_prefix') + checked.length + tr('admin_delete_suffix') + names + tr('admin_delete_final'));
  if(!ok) return;
  const ids = checked.map(cb => cb.value);
  fetch('/admin/delete-multiple', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({ids: ids})
  }).then(r => {
    if(r.ok){ window.location.href = '/'; }
    else { alert(tr('delete_error')); }
  }).catch(() => alert(tr('network_error')));
}


/* ── Resize left panel ── */
(function() {
  var handle = document.getElementById('resize-handle');
  var main   = document.getElementById('main-layout');
  if (!handle || !main) return;
  var dragging = false, startX = 0, startW = 0;

  handle.addEventListener('mousedown', function(e) {
    dragging = true;
    startX = e.clientX;
    startW = document.getElementById('left-panel').getBoundingClientRect().width;
    handle.classList.add('dragging');
    document.body.style.cursor = 'col-resize';
    document.body.style.userSelect = 'none';
    e.preventDefault();
  });

  document.addEventListener('mousemove', function(e) {
    if (!dragging) return;
    var delta = e.clientX - startX;
    var newW  = Math.min(Math.max(startW + delta, 220), 700);
    main.style.gridTemplateColumns = newW + 'px 6px 1fr';
    document.documentElement.style.setProperty('--left-panel-w', newW + 'px');
  });

  document.addEventListener('mouseup', function() {
    if (!dragging) return;
    dragging = false;
    handle.classList.remove('dragging');
    document.body.style.cursor = '';
    document.body.style.userSelect = '';
  });
})();

/* ── Arrivée sur l'accueil via « Nouveau membre » ──
   On empêche le navigateur de restaurer l'ancien défilement, et si on vient
   de cliquer « Nouveau membre » depuis une page d'édition, on se positionne en
   haut du formulaire vierge avec le curseur dans Prénom. */
(function(){
  try { if ('scrollRestoration' in history) history.scrollRestoration = 'manual'; } catch(e){}
  var isNewForm = new URLSearchParams(window.location.search).get('new') === '1';
  var innerForm = document.querySelector('#member-form form');
  var isAddForm = innerForm && innerForm.getAttribute('action') === '/add';
  if (!(isNewForm && isAddForm)) return;
  // Scroll du panneau gauche vers le formulaire (maintenant en bas du panneau)
  var panel = document.getElementById('left-panel');
  var form = document.getElementById('member-form');
  if (panel && form) {
    setTimeout(function(){
      panel.scrollTop = form.offsetTop;
    }, 50);
    setTimeout(function(){
      panel.scrollTop = form.offsetTop;
    }, 200);
    form.style.transition = 'box-shadow .25s ease';
    form.style.boxShadow = '0 0 0 3px rgba(99,102,241,.6)';
    setTimeout(function(){ form.style.boxShadow = ''; }, 1100);
  }
  var inp = innerForm.querySelector('input[name="prenom"]');
  if (inp) setTimeout(function(){
    try { inp.focus({preventScroll: true}); } catch(e){ inp.focus(); }
  }, 80);
})();
