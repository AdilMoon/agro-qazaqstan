import type {Lang} from './i18n';
const phrases:Record<string,[string,string,string]>={
  "farm": [
    "Менің шаруашылығым",
    "Моё хозяйство",
    "My farm"
  ],
  "team": [
    "Шаруашылықтар",
    "Хозяйства и команда",
    "Workspaces & team"
  ],
  "farmSub": [
    "Әр алқап. Әр маусым. Бір кеңістікте.",
    "Каждое поле. Каждый сезон. В одном пространстве.",
    "Every field. Every season. In one workspace."
  ],
  "fields": [
    "Алқаптар",
    "Поля и сезоны",
    "Fields & seasons"
  ],
  "work": [
    "Жұмыстар",
    "Календарь работ",
    "Work calendar"
  ],
  "insights": [
    "Қорытынды",
    "Итоги сезона",
    "Season insights"
  ],
  "year": [
    "Маусым",
    "Сезон",
    "Season"
  ],
  "search": [
    "Алқапты іздеу",
    "Найти поле",
    "Find a field"
  ],
  "all": [
    "Барлығы",
    "Все",
    "All"
  ],
  "newSeason": [
    "Маусым қосу",
    "Создать сезон",
    "Create season"
  ],
  "editSeason": [
    "Маусымды өңдеу",
    "Редактировать сезон",
    "Edit season"
  ],
  "newWork": [
    "Жұмыс қосу",
    "Добавить работу",
    "Add work"
  ],
  "save": [
    "Сақтау",
    "Сохранить",
    "Save"
  ],
  "cancel": [
    "Жабу",
    "Закрыть",
    "Close"
  ],
  "area": [
    "Егіс ауданы",
    "Посевная площадь",
    "Sown area"
  ],
  "crop": [
    "Дақыл",
    "Культура",
    "Crop"
  ],
  "variety": [
    "Сорт",
    "Сорт",
    "Variety"
  ],
  "sowing": [
    "Егу күні",
    "Дата посева",
    "Sowing date"
  ],
  "harvest": [
    "Жинау күні",
    "Дата уборки",
    "Harvest date"
  ],
  "tonnes": [
    "Өнім, т",
    "Урожай, т",
    "Harvest, t"
  ],
  "notes": [
    "Ескертпе",
    "Заметки",
    "Notes"
  ],
  "ha": [
    "га",
    "га",
    "ha"
  ],
  "noSeason": [
    "Маусым әлі жоқ",
    "Сезон ещё не создан",
    "No season yet"
  ],
  "empty": [
    "Алқаптар табылмады",
    "Поля не найдены",
    "No fields found"
  ],
  "emptyHint": [
    "Каталог арқылы геодеректерді жүктеңіз.",
    "Загрузите GeoJSON или Shapefile в это хозяйство через каталог.",
    "Upload GeoJSON or Shapefile into this workspace using the catalog."
  ],
  "open": [
    "Алқапты ашу",
    "Открыть поле",
    "Open field"
  ],
  "back": [
    "Артқа",
    "Назад к полям",
    "Back to fields"
  ],
  "history": [
    "Дақылдар тарихы",
    "История культур",
    "Crop history"
  ],
  "monitor": [
    "Спутниктік мониторинг",
    "Спутниковый мониторинг",
    "Satellite monitoring"
  ],
  "noTimeline": [
    "Бұл контур үшін есеп жоқ",
    "Для этого контура ещё нет расчётов",
    "No analyses for this boundary yet"
  ],
  "run": [
    "Есептеу",
    "Запустить расчёт",
    "Run analysis"
  ],
  "raster": [
    "Жабық растр",
    "Закрытый растровый слой",
    "Private raster layer"
  ],
  "rasterHint": [
    "Осы шаруашылықтың жабық растрын таңдаңыз.",
    "Выберите закрытый растр этого хозяйства с подходящей конфиденциальностью.",
    "Choose a private raster from this workspace with suitable confidentiality."
  ],
  "queued": [
    "Есеп кезекке қосылды",
    "Расчёт поставлен в очередь",
    "Analysis queued"
  ],
  "loading": [
    "Жүктелуде…",
    "Загрузка…",
    "Loading…"
  ],
  "retry": [
    "Қайталау",
    "Повторить",
    "Retry"
  ],
  "planned": [
    "Жоспарланған",
    "Запланировано",
    "Planned"
  ],
  "active": [
    "Өсіп жатыр",
    "Вегетация",
    "Growing"
  ],
  "harvested": [
    "Жиналды",
    "Урожай собран",
    "Harvested"
  ],
  "closed": [
    "Аяқталды",
    "Сезон закрыт",
    "Closed"
  ],
  "in_progress": [
    "Орындалуда",
    "В процессе",
    "In progress"
  ],
  "completed": [
    "Орындалды",
    "Выполнено",
    "Completed"
  ],
  "cancelled": [
    "Тоқтатылды",
    "Отменено",
    "Cancelled"
  ],
  "activate": [
    "Маусымды бастау",
    "Начать сезон",
    "Start season"
  ],
  "harvestAction": [
    "Жинауды растау",
    "Подтвердить сбор",
    "Confirm harvest"
  ],
  "closeSeason": [
    "Маусымды аяқтау",
    "Закрыть сезон",
    "Close season"
  ],
  "start": [
    "Бастау",
    "Начать",
    "Start"
  ],
  "finish": [
    "Аяқтау",
    "Завершить",
    "Complete"
  ],
  "cancelWork": [
    "Болдырмау",
    "Отменить работу",
    "Cancel work"
  ],
  "completedOn": [
    "Орындалған күн",
    "Дата выполнения",
    "Completion date"
  ],
  "title": [
    "Жұмыс атауы",
    "Название работы",
    "Work title"
  ],
  "kind": [
    "Жұмыс түрі",
    "Вид работы",
    "Work type"
  ],
  "plannedDate": [
    "Жоспарланған күн",
    "Плановая дата",
    "Planned date"
  ],
  "cost": [
    "Жұмыс құны",
    "Стоимость работы",
    "Work cost"
  ],
  "quantity": [
    "Ресурс көлемі",
    "Количество ресурса",
    "Resource quantity"
  ],
  "unit": [
    "Өлшем",
    "Единица",
    "Unit"
  ],
  "assignee": [
    "Орындаушы",
    "Исполнитель",
    "Assignee"
  ],
  "unassigned": [
    "Тағайындалмаған",
    "Не назначен",
    "Unassigned"
  ],
  "from": [
    "Бастап",
    "С даты",
    "From"
  ],
  "to": [
    "Дейін",
    "По дату",
    "To"
  ],
  "noWork": [
    "Жұмыс әлі жоқ",
    "Работы пока не запланированы",
    "No work scheduled"
  ],
  "noWorkHint": [
    "Алқап маусымын ашып, жұмыс қосыңыз.",
    "Откройте сезон поля и добавьте первую работу.",
    "Open a field season to add its first task."
  ],
  "registered": [
    "Маусымдар",
    "Сезонов в учёте",
    "Registered seasons"
  ],
  "yield": [
    "Өнімділік, т/га",
    "Урожайность, т/га",
    "Yield, t/ha"
  ],
  "spent": [
    "Орындалған жұмыстар құны",
    "Затраты на выполненные работы",
    "Completed work costs"
  ],
  "pending": [
    "Жоспардағы шығын",
    "Плановые затраты",
    "Pending work cost"
  ],
  "harvestedArea": [
    "Жиналған аудан",
    "Убранная площадь",
    "Harvested area"
  ],
  "summaryNote": [
    "Осы шаруашылықтың енгізілген деректері.",
    "По введённым данным текущего хозяйства.",
    "Based on records in this workspace."
  ],
  "costNote": [
    "Көрсетілген сомалар; бухгалтерлік пайда емес.",
    "Указанные суммы работ; это не бухгалтерский расчёт прибыли.",
    "Recorded work amounts, not accounting profit."
  ],
  "wheat": [
    "Бидай",
    "Пшеница",
    "Wheat"
  ],
  "barley": [
    "Арпа",
    "Ячмень",
    "Barley"
  ],
  "corn": [
    "Жүгері",
    "Кукуруза",
    "Corn"
  ],
  "sunflower": [
    "Күнбағыс",
    "Подсолнечник",
    "Sunflower"
  ],
  "rapeseed": [
    "Рапс",
    "Рапс",
    "Rapeseed"
  ],
  "rice": [
    "Күріш",
    "Рис",
    "Rice"
  ],
  "cotton": [
    "Мақта",
    "Хлопок",
    "Cotton"
  ],
  "alfalfa": [
    "Жоңышқа",
    "Люцерна",
    "Alfalfa"
  ],
  "pasture": [
    "Жайылым",
    "Пастбище",
    "Pasture"
  ],
  "fallow": [
    "Пар",
    "Пар",
    "Fallow"
  ],
  "other": [
    "Басқа",
    "Другое",
    "Other"
  ],
  "fertilizing": [
    "Тыңайту",
    "Внесение удобрений",
    "Fertilizing"
  ],
  "irrigation": [
    "Суару",
    "Полив",
    "Irrigation"
  ],
  "spraying": [
    "Бүрку",
    "Опрыскивание",
    "Spraying"
  ],
  "scouting": [
    "Тексеру",
    "Осмотр поля",
    "Scouting"
  ],
  "harvesting": [
    "Жинау",
    "Уборка урожая",
    "Harvesting"
  ],
  "sowingKind": [
    "Егу",
    "Посев",
    "Sowing"
  ],
  "newWorkspace": [
    "Шаруашылық құру",
    "Создать хозяйство",
    "Create workspace"
  ],
  "workspaceName": [
    "Атауы",
    "Название хозяйства",
    "Workspace name"
  ],
  "personal": [
    "Жеке кеңістік",
    "Личное пространство",
    "Personal workspace"
  ],
  "members": [
    "Қатысушылар",
    "Участники",
    "Members"
  ],
  "invite": [
    "Қатысушы қосу",
    "Добавить участника",
    "Add member"
  ],
  "email": [
    "Email",
    "Email",
    "Email"
  ],
  "role": [
    "Құқықтар",
    "Права",
    "Role"
  ],
  "owner": [
    "Иесі",
    "Владелец",
    "Owner"
  ],
  "manager": [
    "Басқарушы",
    "Управляющий",
    "Manager"
  ],
  "editor": [
    "Редактор",
    "Редактор",
    "Editor"
  ],
  "viewer": [
    "Көруші",
    "Наблюдатель",
    "Viewer"
  ],
  "remove": [
    "Қатысушыны шығару",
    "Исключить участника",
    "Remove member"
  ],
  "personalNote": [
    "Бірге жұмыс істеу үшін топтық шаруашылық құрыңыз.",
    "Для совместной работы создайте отдельное хозяйство.",
    "Create a team workspace to collaborate."
  ],
  "memberNote": [
    "Қатысушының email мекенжайы расталған болуы керек.",
    "У пользователя должен быть подтверждённый аккаунт. Письмо не отправляется.",
    "The user must have a verified account. No email is sent."
  ],
  "saved": [
    "Сақталды",
    "Изменения сохранены",
    "Changes saved"
  ],
  "readonly": [
    "Тек оқу",
    "Только просмотр",
    "Read only"
  ],
  "rows": [
    "жазба",
    "записей",
    "records"
  ],
  "prev": [
    "Алдыңғы",
    "Назад",
    "Previous"
  ],
  "next": [
    "Келесі",
    "Далее",
    "Next"
  ],
  "geometry": [
    "Нақты контур",
    "Контур из каталога",
    "Catalog geometry"
  ],
  "workNote": [
    "Аяқталған жұмыстар өзгертілмейді.",
    "Выполненные и отменённые работы сохраняются без редактирования.",
    "Finalized work is retained as read-only history."
  ],
  "confirm": [
    "Растау",
    "Подтвердить",
    "Confirm"
  ],
  "confirmNote": [
    "Бұл өзгеріс журналда сақталады.",
    "Действие сохранится в журнале. Завершённые записи нельзя редактировать.",
    "This action is audited. Finalized records cannot be edited."
  ],
  "timelineNote": [
    "Тек осы контур. Қайталама есептер бөлек.",
    "Только этот контур. Повторные расчёты показаны отдельно.",
    "Exact boundary only. Repeated runs appear separately."
  ],
  "field": [
    "Алқап",
    "Поле",
    "Field"
  ],
  "workspacesHint": [
    "Команда мен деректерге қолжетімділік",
    "Команда и доступ к данным",
    "Team and data access"
  ],
  "details": [
    "Маусым деректері",
    "Данные сезона",
    "Season details"
  ],
  "notAccountant": [
    "Жоспарлау және далалық есеп",
    "Планирование и полевой учёт",
    "Planning and field records"
  ],
  "harvestTotal": [
    "Жиналған өнім",
    "Собранный урожай",
    "Recorded harvest"
  ],
  "tonneUnit": [
    "т",
    "т",
    "t"
  ],
  "yieldUnit": [
    "т/га",
    "т/га",
    "t/ha"
  ],
  "fieldCount": [
    "алқап",
    "полей",
    "fields"
  ],
  "seasonCount": [
    "маусым",
    "сезонов",
    "seasons"
  ],
  "yearTitle": [
    "Маусым қорытындысы",
    "Сезон под контролем",
    "Your season at a glance"
  ],
  "noRaster": [
    "Осы шаруашылыққа жеке GeoTIFF жүктеңіз.",
    "Загрузите приватный GeoTIFF в это хозяйство.",
    "Upload a private GeoTIFF to this workspace."
  ],
  "stale": [
    "Деректерді жаңарту",
    "Обновить данные",
    "Refresh data"
  ],
  "farmHeroSub": [
    "Егісті жоспарлау, дала жұмыстары және нақты жиналған өнім.",
    "Планирование посевов, полевые работы и фактический урожай.",
    "Crop planning, field operations and recorded harvest."
  ],
  "operations": [
    "Дала жұмыстары",
    "Операционная работа",
    "Field operations"
  ],
  "exportCsv": [
    "CSV жүктеу",
    "Скачать CSV",
    "Download CSV"
  ],
  "searchWork": [
    "Жұмыс не алқап іздеу",
    "Найти работу или поле",
    "Search work or field"
  ],
  "month": [
    "Ай",
    "Месяц",
    "Month"
  ],
  "allYear": [
    "Бүкіл жыл",
    "Весь год",
    "Whole year"
  ],
  "workStatus": [
    "Жұмыс мәртебесі",
    "Статус работы",
    "Work status"
  ],
  "mine": [
    "Маған тағайындалған",
    "Назначенные мне",
    "Assigned to me"
  ],
  "onlyOverdue": [
    "Тек мерзімі өткен",
    "Только просроченные",
    "Overdue only"
  ],
  "clearFilters": [
    "Сүзгілерді тазалау",
    "Сбросить фильтры",
    "Clear filters"
  ],
  "matchingWorks": [
    "Жұмыстар",
    "Работ найдено",
    "Matching works"
  ],
  "overdue": [
    "Мерзімі өткен",
    "Просрочено",
    "Overdue"
  ],
  "recordedCost": [
    "Есептегі сома",
    "Сумма по выборке",
    "Recorded amount"
  ],
  "calendarHint": [
    "Күнді таңдаңыз. Белгілер барлық беттердегі жұмыстарды қамтиды.",
    "Нажмите на день. Метки учитывают работы на всех страницах.",
    "Select a day. Markers include work across every page."
  ],
  "agenda": [
    "Жұмыс жоспары",
    "План работ",
    "Work agenda"
  ],
  "asOf": [
    "Есеп күні",
    "На дату",
    "As of"
  ],
  "noMatchingWorks": [
    "Сәйкес жұмыстар жоқ",
    "Подходящих работ нет",
    "No matching work"
  ],
  "calendarEmptyHint": [
    "Сүзгілерді өзгертіңіз немесе алқап маусымында жұмыс қосыңыз.",
    "Измените фильтры или добавьте работу в карточке сезона поля.",
    "Change filters or add work in a field season."
  ],
  "calendarCostHint": [
    "Сома сүзгіленген жұмыстар бойынша, тоқтатылған жұмыстар есепке алынбайды. Бұл бухгалтерлік есеп емес.",
    "Сумма учитывает всю выборку без отменённых работ. Это полевой учёт, не бухгалтерская отчётность.",
    "Amount covers all filtered work, excluding cancelled records. This is a field register, not an accounting report."
  ],
  "calendarYear": [
    "Жоспар жылы",
    "Год планирования",
    "Planning year"
  ]
};
export const farmT=(lang:Lang)=>(key:string)=>phrases[key]?.[{kk:0,ru:1,en:2}[lang]]||key;
