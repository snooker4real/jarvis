import time

import sysinfo

assert sysinfo.cpu_percent([100, 50, 800, 0], [130, 70, 900, 0]) == 33.3  # 50 busy ticks of 150
assert sysinfo.cpu_percent([1, 1, 1, 1], [1, 1, 1, 1]) is None
ticks = sysinfo.cpu_ticks()
assert len(ticks) == 4 and ticks[2] > 0  # the real kernel call works

vm = """Mach Virtual Memory Statistics: (page size of 16384 bytes)
Pages free:                                     3850.
Pages active:                                  74273.
Pages inactive:                                69699.
Pages wired down:                              40000.
Pages occupied by compressor:                  10000.
"""
# (74273 + 40000 + 10000) pages * 16 KiB / 8 GiB
assert sysinfo.parse_vm_stat(vm, 8 * 1024**3) == round(124273 * 16384 / 8 / 1024**3 * 100, 1)

net = """Name       Mtu   Network       Address            Ipkts Ierrs     Ibytes    Opkts Oerrs     Obytes  Coll
lo0        16384 <Link#1>                       1588369     0 1662153766  1588369     0 1662153766     0
en0        1500  <Link#14>  aa:bb:cc:dd:ee:ff   100     0       5000      80     0       3000     0
en0        1500  192.168.1     192.168.1.5       100     -       5000      80     -       3000     -
en1        1500  <Link#15>                      10      0       700       5      0       200      0
"""
assert sysinfo.parse_netstat(net) == (5700, 3200)  # lo0 ignored, 2nd en0 row (IP) ignored, address-less en1 counted

assert abs(sysinfo.parse_boottime("{ sec = %d, usec = 1 } x" % (time.time() - 100)) - 100) <= 2
assert sysinfo.parse_boottime("garbage") is None
print("sysinfo ok")
