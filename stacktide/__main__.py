import argparse

from .web.server import create_server


def main():
    parser = argparse.ArgumentParser(description='启动栈汐排程工作台')
    parser.add_argument('--port', type=int, default=8755)
    config = parser.parse_args()
    with create_server('127.0.0.1', config.port) as server:
        print(f'栈汐工作台  http://127.0.0.1:{server.server_port}/stacktide/', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == '__main__':
    main()
