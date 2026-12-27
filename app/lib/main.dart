import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';

const apiUrl = String.fromEnvironment(
  'API_URL',
  defaultValue: 'http://127.0.0.1:8000',
);

final dio = Dio(BaseOptions(baseUrl: apiUrl, connectTimeout: Duration(seconds: 10)));
const secureStorage = FlutterSecureStorage();

void main() => runApp(const OhosApp());

class OhosApp extends StatelessWidget {
  const OhosApp({super.key});

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'ONE HEALTHCARE OS',
      theme: ThemeData(
        colorScheme: ColorScheme.fromSeed(seedColor: const Color(0xFF00796B), brightness: Brightness.light),
        useMaterial3: true,
      ),
      darkTheme: ThemeData(
        colorScheme: ColorScheme.fromSeed(seedColor: const Color(0xFF00796B), brightness: Brightness.dark),
        useMaterial3: true,
      ),
      home: const LoginPage(),
    );
  }
}

class LoginPage extends StatefulWidget {
  const LoginPage({super.key});
  @override
  State<LoginPage> createState() => _LoginPageState();
}

class _LoginPageState extends State<LoginPage> {
  final email = TextEditingController(text: 'reception@a.demo');
  final password = TextEditingController();
  bool loading = false;
  String error = '';

  Future<void> signIn() async {
    final navigator = Navigator.of(context);
    setState(() {
      loading = true;
      error = '';
    });
    try {
      final response = await dio.post('/login', data: {
        'email': email.text.trim(),
        'password': password.text,
      });
      await secureStorage.write(key: 'ohos_token', value: response.data['token']);
      dio.options.headers['Authorization'] = 'Bearer ${response.data['token']}';
      if (!context.mounted) return;
      navigator.pushReplacement(
        MaterialPageRoute(builder: (_) => Dashboard(role: response.data['role'])),
      );
    } on DioException catch (e) {
      setState(() => error = e.response?.data['detail']?.toString() ?? e.message ?? 'Login failed');
    } finally {
      if (mounted) setState(() => loading = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: Center(
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 420),
          child: Card(
            margin: const EdgeInsets.all(24),
            child: Padding(
              padding: const EdgeInsets.all(24),
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  const Icon(Icons.local_hospital, size: 56),
                  const SizedBox(height: 12),
                  Text('ONE HEALTHCARE OS', style: Theme.of(context).textTheme.headlineSmall),
                  const SizedBox(height: 24),
                  TextField(controller: email, decoration: const InputDecoration(labelText: 'Email', border: OutlineInputBorder())),
                  const SizedBox(height: 12),
                  TextField(controller: password, obscureText: true, decoration: const InputDecoration(labelText: 'Password', border: OutlineInputBorder())),
                  const SizedBox(height: 12),
                  if (error.isNotEmpty) Text(error, style: TextStyle(color: Theme.of(context).colorScheme.error)),
                  const SizedBox(height: 12),
                  FilledButton.icon(
                    onPressed: loading ? null : signIn,
                    icon: const Icon(Icons.login),
                    label: Text(loading ? 'Signing in...' : 'Sign in'),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}

class Dashboard extends StatefulWidget {
  const Dashboard({super.key, required this.role});
  final String role;

  @override
  State<Dashboard> createState() => _DashboardState();
}

class _DashboardState extends State<Dashboard> {
  int index = 0;
  List patients = [];
  List beds = [];
  List appointments = [];
  List doctors = [];
  String message = '';

  @override
  void initState() {
    super.initState();
    load();
  }

  Future<void> load() async {
    try {
      final patientResponse = await dio.get('/patients').catchError((_) => Response(requestOptions: RequestOptions(path: '/patients'), data: <dynamic>[]));
      final bedResponse = await dio.get('/beds').catchError((_) => Response(requestOptions: RequestOptions(path: '/beds'), data: <dynamic>[]));
      final appointmentResponse = await dio.get('/appointments').catchError((_) => Response(requestOptions: RequestOptions(path: '/appointments'), data: <dynamic>[]));
      Response doctorResponse = Response(requestOptions: RequestOptions(path: '/doctors'), data: <dynamic>[]);
      if (widget.role == 'administrator' || widget.role == 'receptionist') {
        doctorResponse = await dio.get('/doctors').catchError((_) => Response(requestOptions: RequestOptions(path: '/doctors'), data: <dynamic>[]));
      }
      setState(() {
        patients = patientResponse.data;
        beds = bedResponse.data;
        appointments = appointmentResponse.data;
        doctors = doctorResponse.data;
        message = '';
      });
    } on DioException catch (e) {
      setState(() => message = e.response?.data['detail']?.toString() ?? e.message ?? 'Request failed');
    }
  }

  Future<void> run(Future<void> Function() action) async {
    try {
      await action();
      await load();
      setState(() => message = 'Saved');
    } on DioException catch (e) {
      setState(() => message = e.response?.data['detail']?.toString() ?? e.message ?? 'Request failed');
    }
  }

  Future<void> signOut() async {
    await secureStorage.delete(key: 'ohos_token');
    dio.options.headers.remove('Authorization');
    if (!mounted) return;
    Navigator.of(context).pushReplacement(MaterialPageRoute(builder: (_) => const LoginPage()));
  }

  @override
  Widget build(BuildContext context) {
    final pages = [
      _PatientsPage(patients: patients, canWrite: widget.role == 'receptionist' || widget.role == 'administrator', onSaved: load),
      _BedsPage(beds: beds, canWrite: widget.role == 'receptionist' || widget.role == 'administrator', patients: patients, run: run),
      _AppointmentsPage(appointments: appointments, doctors: doctors, patients: patients, canWrite: widget.role == 'receptionist' || widget.role == 'administrator', run: run),
      _ModulePage(title: 'Admissions', path: '/admissions'),
      _ModulePage(title: 'Clinical Records', path: '/prescriptions'),
      _ModulePage(title: 'Laboratory', path: '/lab-orders'),
      _ModulePage(title: 'Inventory', path: '/inventory'),
      _ModulePage(title: 'Billing', path: '/invoices'),
      _ModulePage(title: 'Tasks', path: '/tasks'),
    ];
    return Scaffold(
      appBar: AppBar(
        title: Text('ONE HEALTHCARE OS — ${widget.role}'),
        actions: [IconButton(onPressed: signOut, tooltip: 'Sign out', icon: const Icon(Icons.logout))],
      ),
      body: Column(
        children: [
          if (message.isNotEmpty) MaterialBanner(content: Text(message), actions: [TextButton(onPressed: () => setState(() => message = ''), child: const Text('Dismiss'))]),
          Expanded(child: pages[index]),
        ],
      ),
      bottomNavigationBar: NavigationBar(
        selectedIndex: index,
        onDestinationSelected: (value) => setState(() => index = value),
        destinations: const [
          NavigationDestination(icon: Icon(Icons.people), label: 'Patients'),
          NavigationDestination(icon: Icon(Icons.bed), label: 'Beds'),
          NavigationDestination(icon: Icon(Icons.calendar_month), label: 'Appointments'),
          NavigationDestination(icon: Icon(Icons.hotel), label: 'Admissions'),
          NavigationDestination(icon: Icon(Icons.medical_services), label: 'Clinical'),
          NavigationDestination(icon: Icon(Icons.science), label: 'Laboratory'),
          NavigationDestination(icon: Icon(Icons.inventory_2), label: 'Inventory'),
          NavigationDestination(icon: Icon(Icons.receipt_long), label: 'Billing'),
          NavigationDestination(icon: Icon(Icons.task_alt), label: 'Tasks'),
        ],
      ),
    );
  }
}

class _ModulePage extends StatefulWidget {
  const _ModulePage({required this.title, required this.path});
  final String title, path;
  @override
  State<_ModulePage> createState() => _ModulePageState();
}

class _ModulePageState extends State<_ModulePage> {
  List rows = [];
  String error = '';
  bool loading = true;

  @override
  void initState() {
    super.initState();
    load();
  }

  Future<void> load() async {
    setState(() {
      loading = true;
      error = '';
    });
    try {
      final response = await dio.get(widget.path);
      setState(() => rows = response.data is List ? response.data : []);
    } on DioException catch (e) {
      setState(() => error = e.response?.data['detail']?.toString() ?? e.message ?? 'Unable to load ${widget.title}');
    } finally {
      if (mounted) setState(() => loading = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    if (loading) return const Center(child: CircularProgressIndicator());
    if (error.isNotEmpty) return Center(child: Text(error));
    if (rows.isEmpty) return Center(child: Text('No ${widget.title.toLowerCase()} records'));
    return RefreshIndicator(
      onRefresh: load,
      child: ListView(
        children: [
          for (final row in rows)
            ListTile(
              leading: const Icon(Icons.description_outlined),
              title: Text(row['name']?.toString() ?? row['title']?.toString() ?? row['test_name']?.toString() ?? row['invoice_number']?.toString() ?? '#${row['id']}'),
              subtitle: Text(row['status']?.toString() ?? row['sku']?.toString() ?? row['quantity']?.toString() ?? row['reason']?.toString() ?? ''),
            ),
        ],
      ),
    );
  }
}

class _PatientsPage extends StatelessWidget {
  const _PatientsPage({required this.patients, required this.canWrite, required this.onSaved});
  final List patients;
  final bool canWrite;
  final Future<void> Function() onSaved;

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      floatingActionButton: canWrite
          ? FloatingActionButton(onPressed: () => showDialog(context: context, builder: (_) => _PatientDialog(onSaved: onSaved)), child: const Icon(Icons.person_add))
          : null,
      body: ListView(
        children: [
          for (final patient in patients)
            ListTile(
              leading: const CircleAvatar(child: Icon(Icons.person)),
              title: Text('${patient['name']}'),
              subtitle: Text('${patient['uhid']} • ${patient['phone']}'),
            ),
          if (patients.isEmpty) const Padding(padding: EdgeInsets.all(32), child: Center(child: Text('No patients registered'))),
        ],
      ),
    );
  }
}

class _PatientDialog extends StatefulWidget {
  const _PatientDialog({required this.onSaved});
  final Future<void> Function() onSaved;
  @override
  State<_PatientDialog> createState() => _PatientDialogState();
}

class _PatientDialogState extends State<_PatientDialog> {
  final name = TextEditingController();
  final phone = TextEditingController();
  String? error;

  Future<void> save() async {
    try {
      await dio.post('/patients', data: {'name': name.text, 'phone': phone.text});
      await widget.onSaved();
      if (mounted) Navigator.of(context).pop();
    } on DioException catch (e) {
      setState(() => error = e.response?.data['detail']?.toString() ?? e.message);
    }
  }

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      title: const Text('Register patient'),
      content: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          TextField(controller: name, decoration: const InputDecoration(labelText: 'Patient name')),
          TextField(controller: phone, keyboardType: TextInputType.phone, decoration: const InputDecoration(labelText: 'Phone')),
          if (error != null) Text(error!, style: TextStyle(color: Theme.of(context).colorScheme.error)),
        ],
      ),
      actions: [
        TextButton(onPressed: () => Navigator.of(context).pop(), child: const Text('Cancel')),
        FilledButton(onPressed: save, child: const Text('Register')),
      ],
    );
  }
}

class _BedsPage extends StatelessWidget {
  const _BedsPage({required this.beds, required this.canWrite, required this.patients, required this.run});
  final List beds, patients;
  final bool canWrite;
  final Future<void> Function(Future<void> Function()) run;

  @override
  Widget build(BuildContext context) {
    return GridView.builder(
      padding: const EdgeInsets.all(16),
      gridDelegate: const SliverGridDelegateWithMaxCrossAxisExtent(maxCrossAxisExtent: 260, mainAxisExtent: 180),
      itemCount: beds.length,
      itemBuilder: (_, i) {
        final bed = beds[i];
        final occupied = bed['patient_id'] != null;
        return Card(
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text('Bed ${bed['label']}', style: Theme.of(context).textTheme.titleMedium),
                Text('${bed['ward']} • ${bed['status']}'),
                const Spacer(),
                if (canWrite)
                  FilledButton(
                    onPressed: () => run(() async {
                      if (occupied) {
                        await dio.post('/beds/${bed['id']}', data: {'patient_id': null, 'status': 'available'});
                      } else if (patients.isNotEmpty) {
                        await dio.post('/beds/${bed['id']}', data: {'patient_id': patients.first['id'], 'status': 'occupied'});
                      }
                    }),
                    child: Text(occupied ? 'Release' : 'Assign newest'),
                  ),
              ],
            ),
          ),
        );
      },
    );
  }
}

class _AppointmentsPage extends StatelessWidget {
  const _AppointmentsPage({required this.appointments, required this.doctors, required this.patients, required this.canWrite, required this.run});
  final List appointments, doctors, patients;
  final bool canWrite;
  final Future<void> Function(Future<void> Function()) run;

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      floatingActionButton: canWrite
          ? FloatingActionButton(onPressed: () => showDialog(context: context, builder: (_) => _AppointmentDialog(doctors: doctors, patients: patients, run: run)), child: const Icon(Icons.add))
          : null,
      body: ListView(
        children: [
          for (final appointment in appointments)
            ListTile(
              leading: const Icon(Icons.event),
              title: Text('Patient #${appointment['patient_id']} • Doctor #${appointment['doctor_id']}'),
              subtitle: Text('${appointment['slot']} • ${appointment['status']}'),
              trailing: canWrite && appointment['status'] == 'booked'
                  ? TextButton(onPressed: () => run(() => dio.post('/appointments/${appointment['id']}/cancel')), child: const Text('Cancel'))
                  : null,
            ),
        ],
      ),
    );
  }
}

class _AppointmentDialog extends StatefulWidget {
  const _AppointmentDialog({required this.doctors, required this.patients, required this.run});
  final List doctors, patients;
  final Future<void> Function(Future<void> Function()) run;
  @override
  State<_AppointmentDialog> createState() => _AppointmentDialogState();
}

class _AppointmentDialogState extends State<_AppointmentDialog> {
  int? patientId, doctorId;
  final slot = TextEditingController(text: '2027-01-05T10:00');

  @override
  void initState() {
    super.initState();
    if (widget.patients.isNotEmpty) patientId = widget.patients.first['id'];
    if (widget.doctors.isNotEmpty) doctorId = widget.doctors.first['id'];
  }

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      title: const Text('Book appointment'),
      content: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          DropdownButtonFormField<int>(
            initialValue: patientId,
            items: [for (final p in widget.patients) DropdownMenuItem(value: p['id'], child: Text(p['name']))],
            onChanged: (value) => setState(() => patientId = value),
            decoration: const InputDecoration(labelText: 'Patient'),
          ),
          DropdownButtonFormField<int>(
            initialValue: doctorId,
            items: [for (final d in widget.doctors) DropdownMenuItem(value: d['id'], child: Text(d['email']))],
            onChanged: (value) => setState(() => doctorId = value),
            decoration: const InputDecoration(labelText: 'Doctor'),
          ),
          TextField(controller: slot, decoration: const InputDecoration(labelText: 'Slot (YYYY-MM-DDTHH:MM)')),
        ],
      ),
      actions: [
        TextButton(onPressed: () => Navigator.of(context).pop(), child: const Text('Cancel')),
        FilledButton(
          onPressed: () async {
            final navigator = Navigator.of(context);
            await widget.run(() async {
              await dio.post('/appointments', data: {'patient_id': patientId, 'doctor_id': doctorId, 'slot': slot.text});
            });
            if (!context.mounted) return;
            navigator.pop();
          },
          child: const Text('Book'),
        ),
      ],
    );
  }
}
