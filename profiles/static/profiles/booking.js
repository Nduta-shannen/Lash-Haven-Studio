const bookingLayout = document.querySelector('.booking-layout');

if (bookingLayout) {
    const availabilityUrl = bookingLayout.dataset.availabilityUrl;
    const calendar = document.querySelector('#appointment-calendar');
    const monthTitle = document.querySelector('#calendar-month');
    const message = document.querySelector('#availability-message');
    const timeSlots = document.querySelector('#time-slots');
    const dateField = document.querySelector('#id_appointment_date');
    const timeField = document.querySelector('#id_appointment_time');
    const submitButton = document.querySelector('#submit-booking');
    const today = new Date();
    today.setHours(0, 0, 0, 0);
    let visibleMonth = new Date(today.getFullYear(), today.getMonth(), 1);

    function isoDate(year, month, day) {
        return `${year}-${String(month + 1).padStart(2, '0')}-${String(day).padStart(2, '0')}`;
    }

    function clearSelection() {
        dateField.value = '';
        timeField.value = '';
        submitButton.disabled = true;
        timeSlots.replaceChildren();
    }

    async function loadTimes(day, selectedButton) {
        clearSelection();
        selectedButton.classList.add('selected');
        dateField.value = day;
        message.textContent = 'Checking appointment times…';
        try {
            const response = await fetch(`${availabilityUrl}?date=${encodeURIComponent(day)}`);
            const data = await response.json();
            timeSlots.replaceChildren();
            if (!data.slots.length) {
                message.textContent = 'No appointment times are available on this day.';
                dateField.value = '';
                return;
            }
            message.textContent = `Available times for ${new Date(`${day}T12:00:00`).toLocaleDateString(undefined, { weekday: 'long', month: 'long', day: 'numeric' })}`;
            data.slots.forEach((slot) => {
                const button = document.createElement('button');
                button.type = 'button';
                button.className = 'time-slot';
                button.textContent = `${formatTime(slot.start)}–${formatTime(slot.end)}`;
                button.addEventListener('click', () => {
                    timeSlots.querySelectorAll('.time-slot').forEach((item) => item.classList.remove('selected'));
                    button.classList.add('selected');
                    timeField.value = slot.start;
                    submitButton.disabled = false;
                });
                timeSlots.append(button);
            });
        } catch {
            message.textContent = 'Could not load times. Please refresh and try again.';
        }
    }

    function formatTime(value) {
        const [hour, minute] = value.split(':').map(Number);
        const suffix = hour >= 12 ? 'PM' : 'AM';
        return `${hour % 12 || 12}:${String(minute).padStart(2, '0')} ${suffix}`;
    }

    async function renderCalendar() {
        clearSelection();
        const year = visibleMonth.getFullYear();
        const month = visibleMonth.getMonth();
        const monthString = `${year}-${String(month + 1).padStart(2, '0')}`;
        monthTitle.textContent = visibleMonth.toLocaleDateString(undefined, { month: 'long', year: 'numeric' });
        calendar.replaceChildren();
        ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'].forEach((name) => {
            const heading = document.createElement('span');
            heading.className = 'calendar-weekday';
            heading.textContent = name;
            calendar.append(heading);
        });

        try {
            const response = await fetch(`${availabilityUrl}?month=${monthString}`);
            const data = await response.json();
            const offset = new Date(year, month, 1).getDay();
            for (let blank = 0; blank < offset; blank += 1) {
                const spacer = document.createElement('span');
                spacer.className = 'calendar-spacer';
                calendar.append(spacer);
            }
            data.days.forEach((item) => {
                const dayNumber = Number(item.date.slice(-2));
                const dayDate = new Date(year, month, dayNumber);
                const button = document.createElement('button');
                button.type = 'button';
                button.className = `calendar-day ${item.available ? 'available' : 'unavailable'}`;
                button.textContent = dayNumber;
                button.disabled = !item.available;
                button.setAttribute('aria-label', `${dayDate.toLocaleDateString(undefined, { weekday: 'long', month: 'long', day: 'numeric' })}, ${item.available ? 'available' : 'unavailable'}`);
                if (item.available) {
                    button.addEventListener('click', () => {
                        calendar.querySelectorAll('.calendar-day').forEach((day) => day.classList.remove('selected'));
                        loadTimes(item.date, button);
                    });
                }
                calendar.append(button);
            });
            message.textContent = 'Choose an available date to see times.';
        } catch {
            message.textContent = 'Could not load the calendar. Please refresh and try again.';
        }
    }

    document.querySelector('#previous-month').addEventListener('click', () => {
        const previous = new Date(visibleMonth.getFullYear(), visibleMonth.getMonth() - 1, 1);
        if (previous >= new Date(today.getFullYear(), today.getMonth(), 1)) {
            visibleMonth = previous;
            renderCalendar();
        }
    });
    document.querySelector('#next-month').addEventListener('click', () => {
        visibleMonth = new Date(visibleMonth.getFullYear(), visibleMonth.getMonth() + 1, 1);
        renderCalendar();
    });
    renderCalendar();
}