// Verificacion de acceso. Externo por la CSP sin unsafe-inline.
function campoEquipo(cb) {
    const campo = document.createElement('input');
    campo.type = 'hidden';
    campo.name = 'equipos_ids';
    campo.value = cb.value;
    return campo;
}

    document.addEventListener('DOMContentLoaded', function() {
        const formEntrada = document.getElementById('form-entrada');
        if (formEntrada) {
            formEntrada.addEventListener('submit', function() {
                const checked = document.querySelectorAll('.equipo-checkbox:checked');
                document.getElementById('equipos-entrada').replaceChildren(...Array.from(checked, campoEquipo));
            });
        }

        const formSalida = document.getElementById('form-salida');
        if (formSalida) {
            formSalida.addEventListener('submit', function() {
                const checked = document.querySelectorAll('.equipo-checkbox:checked');
                document.getElementById('equipos-salida').replaceChildren(...Array.from(checked, campoEquipo));
            });
        }
    });

// El boton "Volver al Escaner" antes llevaba onclick inline.
document.addEventListener('DOMContentLoaded', () => {
    const volver = document.getElementById('btn-volver-atras');
    if (volver) volver.addEventListener('click', () => window.history.back());
});
