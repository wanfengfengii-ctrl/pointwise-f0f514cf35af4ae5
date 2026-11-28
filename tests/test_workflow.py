import unittest

from demo import install_sample
from desk.storage import initialize_desk_store
from dispatch.storage import initialize_dispatch_store, open_dispatch_store
from tests.support import Workshop, relation


class WorkflowTests(unittest.TestCase):
    def test_reinitialize_preserves_sample_user_edits_and_bindings(self):
        with Workshop() as workshop:
            round_id = install_sample(workshop.dispatch_db)
            issued = workshop.issue('first', relation('ab', 'A', 'B'), round_id=round_id)
            workshop.load(issued)
            delivery = workshop.deliver('first', 'ab', round_id=round_id)
            revised = workshop.call('dispatch', 'put_manuscript', author='B', manuscript='旧站',
                                    passages=[{'id': 'p1', 'text': '我把旧站的钟拨快。'}])
            workshop.call('dispatch', 'open_round', round_id='user-round', members=['A', 'B'],
                          revision_ids=[revised['revision_id']])
            self.assertEqual(install_sample(workshop.dispatch_db), round_id)
            initialize_dispatch_store(workshop.dispatch_db)
            initialize_desk_store(workshop.desk_db)
            workshop.restart()
            self.assertEqual(workshop.lookup('first', round_id=round_id)['outcome']['delivery'], delivery)
            self.assertEqual(workshop.deliver('first', 'ab', round_id=round_id), delivery)
            later = workshop.issue('second', relation('ab', 'A', 'B'), round_id=round_id)
            self.assertEqual(later['materials']['ab']['revision_id'], delivery['revision_id'])
            self.assertEqual(later['materials']['ab']['passages'][0]['text'], '旧站的钟慢了三分钟。')
            user = workshop.issue('user', relation('ab', 'A', 'B'), round_id='user-round')
            self.assertEqual(user['materials']['ab']['revision_id'], revised['revision_id'])
            self.assertEqual(user['materials']['ab']['passages'], revised['passages'])
            with open_dispatch_store(workshop.dispatch_db) as connection:
                self.assertEqual(connection.execute('SELECT COUNT(*) FROM revisions').fetchone()[0], 4)
                self.assertEqual(connection.execute('SELECT COUNT(*) FROM rounds').fetchone()[0], 2)
                self.assertEqual(connection.execute('SELECT COUNT(*) FROM sample_installations').fetchone()[0], 1)
